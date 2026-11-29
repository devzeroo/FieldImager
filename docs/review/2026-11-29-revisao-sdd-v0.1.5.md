# Revisão técnica da SDD "Portable Imager" v0.1.5

> **Data:** 2026-11-29
> **Objetivo:** levantar lacunas, riscos e melhorias da v0.1.5 e definir o que entra na **FieldImager v1.0**.
> **Resultado:** as decisões desta revisão foram incorporadas em [`docs/SDD.md`](../SDD.md) (v1.0.0-draft).

---

## 1. Resumo executivo

A v0.1.5 é uma boa base: os princípios (fail-closed, identidade por porta física, RO por padrão, label como segunda barreira, baseline assinada, log encadeado) estão corretos e bem motivados. O que falta para começar a implementar é **concretude**: vários pontos estão descritos como intenção ("deverá verificar") sem dizer *como*, e alguns mecanismos têm furos técnicos que, se não tratados no desenho, viram retrabalho depois.

Os sete pontos mais importantes desta revisão:

1. **Separar privilégios.** A UI não pode rodar como root, mas é ela que hoje "aplica RO", "monta TARGET" e "executa ewfacquirestream". A v1 passa a ter um **daemon privilegiado** (`fieldimagerd`) que detém a máquina de estados e os dispositivos, e uma **UI sem privilégios** que só exibe e envia comandos por socket local.
2. **`blockdev --setro` não cobre tudo.** A flag RO do kernel bloqueia escrita pela camada de bloco, mas **não** bloqueia comandos SCSI enviados por `SG_IO`/`/dev/sg*`, nem impede que serviços como **mdadm, LVM, udisks2 e fwupd** ajam sobre o disco no momento do hotplug. A spec precisa de uma lista explícita de serviços removidos/mascarados e da regra udev de RO aplicada o mais cedo possível.
3. **Definir o pipeline de aquisição.** Recomendação: um único leitor (Python, `O_RDONLY`) lê a SOURCE, calcula SHA-256/MD5 em linha, mede progresso e trata setores ilegíveis, e **entrega o fluxo** para o arquivo RAW ou para o `stdin` do `ewfacquirestream`. Assim progresso, hash e tratamento de erro são iguais para RAW e E01.
4. **Definir "verificação".** A spec cita "verificação final" sem dizer o quê. Na v1: reler a imagem gravada no TARGET e comparar o hash com o hash calculado na leitura (RAW: releitura do arquivo; E01: `ewfverify`).
5. **Conflito entre baseline assinada e configuração local.** A calibração das portas gera um arquivo específico de cada aparelho, que não pode estar no manifesto assinado da release. A v1 separa **baseline da release** (assinada fora) e **selo do dispositivo** (hash da configuração local, registrado e auditado).
6. **Instalação por git + baseline assinada.** Clonar o repositório não pode significar "rodar o que está no clone". O `install.sh` copia uma *tag* de release para `/opt/fieldimager` (root, somente leitura) e só habilita o modo operacional se o manifesto da tag estiver assinado. Builds locais rodam em **modo desenvolvimento**, com aviso permanente na tela e marcação no relatório.
7. **Questões do hardware Pi 5** que a spec não cobria: energia nas portas USB (limite de 600 mA sem fonte de 5 A), throttling térmico, relógio sem rede (RTC precisa de bateria), e entrada de texto em touch (teclado virtual).

---

## 2. Pontos fortes que devem ser mantidos

- Fail-closed como princípio transversal, com estados de exceção nomeados.
- Identidade por topologia (`ID_PATH`/sysfs) com calibração e validação a cada boot.
- Label `DestinoForenseRW` como *segunda* barreira, nunca a única (SR-004A).
- Nenhuma formatação no aparelho (SR-004B): reduz muito a superfície de acidente.
- E01 por `ewfacquirestream` encapsulado num adaptador (ADR-005).
- Baseline SHA-256 + Ed25519 com chave privada fora do aparelho.
- Log JSONL com cadeia de hashes.
- Seção "Limitações conhecidas" honesta. É rara e deve continuar.

---

## 3. Lacunas e riscos, por severidade

Legenda: **[C]** crítico (bloqueia a v1 ou compromete a proteção), **[A]** alto, **[M]** médio, **[B]** baixo.

### 3.1 Proteção da SOURCE

| # | Sev. | Problema | Recomendação para a v1 |
|---|---|---|---|
| P1 | C | A flag RO (`BLKROSET`) atua só na camada de bloco. `SG_IO` em `/dev/sdX` e os nós `/dev/sg*` permitem a um processo root enviar comandos SCSI `WRITE` direto ao dispositivo. | Não carregar o módulo `sg` (blacklist), nenhum processo do appliance usa `SG_IO`, e registrar a limitação. O daemon nunca abre a SOURCE com outra flag além de `O_RDONLY`. |
| P2 | C | Serviços que reagem a hotplug podem escrever no disco antes de qualquer verificação: `mdadm` (incremental assembly pode atualizar superblocos), LVM autoactivation, `udisks2` (automount), `fwupd`, `smartd`, `multipathd`, `bcache`. | Lista fechada de pacotes removidos e serviços mascarados no `install.sh`, verificada no pre-check (CHK "serviços proibidos ausentes"). |
| P3 | A | A regra udev de RO não tem ordem definida. Se rodar depois de outra regra que abre o dispositivo, existe uma janela. | Regra `10-fieldimager-ro.rules` com `RUN+="blockdev --setro"` para **todo** `sd*` com `ID_BUS=usb`, disco e partições, antes de qualquer outra regra local. O daemon reaplica e confere a flag em cada partição (`/sys/block/sdX/sdXN/ro`). |
| P4 | A | "Identidade do dispositivo não mudou" não está definida. | Identidade = `ID_PATH` + `ID_SERIAL_SHORT` + tamanho em setores + tamanho de setor lógico + modelo. Mudança em qualquer campo durante a sessão é `SOURCE_IDENTITY_CHANGED` (falha de proteção). |
| P5 | M | Frequência da verificação periódica está em aberto. | Eventos udev + `poll` em `/proc/self/mountinfo` (instantâneo) e verificação ativa a cada **2 s** durante a aquisição e **5 s** fora dela. Registrar um evento-resumo por minuto para não inflar o log. |
| P6 | M | Comportamento após `SESSION_COMPROMISED` está em aberto. | Interromper a aquisição imediatamente, preservar a imagem parcial marcada como `.INCOMPLETA`, desmontar o TARGET, exigir confirmação do operador e registrar no relatório que a sessão está comprometida. Não há "continuar". |
| P7 | B | HPA/DCO e áreas ocultas de discos atrás de pontes USB-SATA não são mencionados. | Registrar em Limitações; fora do escopo da v1. |

### 3.2 TARGET

| # | Sev. | Problema | Recomendação |
|---|---|---|---|
| T1 | A | Não está definido se a escrita é no dispositivo de bloco ou em arquivo. O label é atributo de *filesystem*. | A v1 grava **somente em arquivo**, dentro do filesystem com label `DestinoForenseRW`. Clonagem disco-a-disco fica fora do escopo. O dispositivo de bloco do TARGET continua RO; só o filesystem é montado RW. |
| T2 | A | Filesystems aceitos não estão definidos. FAT32 tem limite de 4 GiB por arquivo. | Aceitar **exFAT e ext4** na v1. FAT32, NTFS e outros são recusados com motivo explícito. |
| T3 | A | "Espaço suficiente" é ambíguo para E01 (compressão variável). | RAW: livre ≥ tamanho da SOURCE + 64 MiB. E01: mesma regra (pior caso, dado incompressível). Sem modo "arriscar". |
| T4 | M | Montagem e ejeção não estão descritas. | Montar em `/run/fieldimager/target` com `rw,nosuid,nodev,noexec,noatime`. Fim da sessão: `sync`, desmontar, e mostrar "Pode remover o destino". |
| T5 | M | Mais de uma partição com o label, ou label em partição e disco sem tabela. | Exatamente **uma** partição com label `DestinoForenseRW`; zero ou mais de uma é recusado. |

### 3.3 Aquisição e hash

| # | Sev. | Problema | Recomendação |
|---|---|---|---|
| A1 | C | Ferramenta RAW em aberto (`dd`/`ddrescue`/própria). | **Leitor próprio** no Imaging Engine: blocos de 4 MiB, `O_RDONLY`, `posix_fadvise(SEQUENTIAL)`. Hash em linha. Mesmo leitor alimenta o `ewfacquirestream` por `stdin`. |
| A2 | C | "Verificação final" sem definição. | RAW: reler o arquivo do TARGET e comparar SHA-256. E01: `ewfverify` e comparação com o hash da leitura. Opcional: segunda leitura da SOURCE (desligada por padrão; dobra o tempo). |
| A3 | A | Tratamento de setores ilegíveis não existe. | Em erro de leitura: tentar de novo setor a setor dentro do bloco, preencher com zeros os setores que falharem, registrar cada faixa em `bad_sectors` no log e no relatório. O hash é do fluxo entregue (com zeros), como fazem as ferramentas usuais. Limite configurável de setores ruins antes de abortar. |
| A4 | M | Pausa em aberto. | **Sem pausa na v1.** Só "Abortar", com confirmação por segurar o botão. Pausa entra na v1.1. |
| A5 | M | Metadados do E01 não definidos. | Mapear Caso → `-C`, Evidência → `-E`, Examinador → `-e`, Descrição → `-D`, Notas → `-N`; formato `-f encase6`; compressão `-c deflate:fast` padrão; segmentos de 2 GiB (`-S`). |
| A6 | B | Velocidade esperada não está registrada. | Referência: USB 3 em controladores separados no Pi 5 (RP1) dá ~300–400 MB/s por porta; SHA-256 com extensões ARMv8 não é o gargalo. NFR de desempenho: ≥ 150 MB/s em RAW com SSD USB 3. |

### 3.4 Integridade do software e instalação

| # | Sev. | Problema | Recomendação |
|---|---|---|---|
| I1 | C | Configuração das portas é local e muda por aparelho, mas a spec quer que ela esteja na baseline assinada. | Separar **release baseline** (assinada fora) e **device seal** (`/etc/fieldimager/device.json` + SHA-256 registrado em `/var/lib/fieldimager/seal`, alterado só pelo fluxo de calibração, sempre auditado). Pre-check valida os dois. |
| I2 | C | Instalação via git sem regra de confiança. | `install.sh` instala uma **tag**, copia para `/opt/fieldimager` como root, verifica `release/manifest.json` + `manifest.sig` com a chave pública. Sem assinatura válida: instalação recusada, exceto com `--dev`. |
| I3 | A | Modelo de ameaça da baseline não está escrito. Um atacante com root pode alterar o próprio verificador. | Escrever explicitamente: a baseline detecta alteração acidental e alteração por usuário sem root. Não protege contra root malicioso. Mitigação futura: secure boot do Pi 5 (chave em OTP, irreversível) e rootfs somente leitura. |
| I4 | A | O que entra no manifesto está em aberto. Hashear todas as bibliotecas do sistema é lento e quebra a cada `apt upgrade`. | Manifesto cobre: código da app, regras udev, units systemd, `modprobe.d`, chave pública, `ewfacquirestream`/`ewfverify`. Bibliotecas do sistema entram como **lista de versões de pacotes** (`dpkg-query`) registrada na sessão, sem bloquear. |
| I5 | M | Atualização do aparelho em aberto. | `sudo fieldimager-update vX.Y.Z`: `git fetch`, checkout da tag, verificação da assinatura, reinstalação, reboot. Sem atualização automática. |

### 3.5 Auditoria

| # | Sev. | Problema | Recomendação |
|---|---|---|---|
| L1 | A | "SHA256(evento + H1)" é ambíguo: como serializar o evento? | JSON canônico (chaves ordenadas, sem espaços, UTF-8, sem o campo `event_hash`). `event_hash = SHA256(prev_hash_hex ‖ canonical_json)`. Hash gênese = `SHA256("FieldImager/" + session_id)`. |
| L2 | A | Cadeia de hashes não detecta **truncamento do final** do log. | Ancorar o hash final em três lugares: relatório, tela de conclusão (impresso em grupos de 4 para o operador anotar) e cópia interna em `/var/lib/fieldimager/sessions/`. |
| L3 | M | Log só no TARGET se perde se o TARGET falhar. | Gravar o log primeiro no armazenamento interno (com `fsync` por evento crítico) e copiar para o TARGET no fim. |
| L4 | M | HMAC/assinatura do log em aberto. | v1: só cadeia + ancoragem. v1.1: chave Ed25519 por aparelho assinando o `session_manifest.json`. |
| L5 | B | Timestamps sem relógio confiável. | Ver H3. Registrar também tempo monotônico em cada evento. |

### 3.6 Hardware Raspberry Pi 5

| # | Sev. | Problema | Recomendação |
|---|---|---|---|
| H1 | A | Com fonte comum, o Pi 5 limita o total das portas USB a 600 mA. HDs 2,5" e alguns SSDs não ligam ou desconectam no meio da aquisição. | Exigir fonte oficial 27 W (5 V/5 A). Pre-check lê o limite de corrente do firmware e `get_throttled`. Sem 5 A: aviso amarelo e recomendação de disco com alimentação própria. |
| H2 | A | Aquisições longas esquentam o SoC; throttling reduz velocidade. | Exigir Active Cooler. Monitorar temperatura e throttling durante a aquisição e registrar no log. |
| H3 | A | Sem rede o relógio pode estar errado; o Pi 5 tem RTC, mas só mantém a hora com bateria. | Exigir bateria do RTC. Pre-check mostra data/hora e pede confirmação do operador; a confirmação e eventual divergência informada vão para o log. |
| H4 | A | Portas: o Pi 5 tem 2× USB 3 (azuis) e 2× USB 2. | SOURCE e TARGET nas **duas USB 3**, que ficam em controladores xHCI diferentes no RP1 (banda total por porta). Storage nas USB 2 é ignorado e mantido RO ("porta não autorizada"). USB 2 internas podem receber teclado. |
| H5 | M | Armazenamento do sistema em cartão SD sofre desgaste e corrupção por queda de energia. | Recomendado NVMe pelo HAT M.2 ou SD de alta resistência. Logs internos em `/var/lib/fieldimager` com `fsync`. |
| H6 | M | Resolução e modelo da tela não confirmados. | UI com layout em unidades lógicas (base 1280×800) e escala por `QT_SCALE_FACTOR`. Funciona em 1920×1200 (escala 1,5) e 1280×800 (escala 1,0). |

### 3.7 Interface

| # | Sev. | Problema | Recomendação |
|---|---|---|---|
| U1 | A | Campos de texto (caso, operador, notas) sem teclado em touch. | Qt Virtual Keyboard (pt-BR), mais: lista de operadores salvos, nome de arquivo gerado automaticamente, último caso lembrado. Teclado USB numa porta USB 2 interna como alternativa. |
| U2 | A | Widgets vs. QML não decidido. | **PySide6 + Qt Quick (QML)**: aceleração pela GPU do Pi 5, gestos e animações nativos, separação limpa entre visual (QML) e lógica (Python). |
| U3 | M | Telas em inglês; usuário e operadores em português. | UI em pt-BR por padrão, com arquivos de tradução Qt (`.ts`) e inglês como segunda língua. Códigos de evento no log permanecem em inglês. |
| U4 | M | Faltam telas de calibração, UNTRUSTED, topologia divergente, falha de proteção e ejeção segura. | Incluídas no redesenho. |
| U5 | M | Não há forma de iniciar nova sessão ou de voltar. | Botão "Nova sessão" na conclusão; "Voltar" nas etapas 2–4; remoção da SOURCE antes da aquisição volta ao passo 2 sem erro. |
| U6 | B | Acesso administrativo em quiosque não definido. | Menu administrativo por toque longo no logotipo + PIN (hash Argon2/scrypt em `/etc/fieldimager`). Calibração e diagnósticos ficam lá. |

### 3.8 Processo e engenharia

| # | Sev. | Problema | Recomendação |
|---|---|---|---|
| E1 | A | Sem forma de desenvolver/testar fora do Pi. | **Modo simulação** (`FIELDIMAGER_SIM=1`): dispositivos falsos e imagens em arquivo, UI completa em qualquer PC. Testes de integração com `loop` e `scsi_debug` no Linux. |
| E2 | M | Requisitos sem rastreabilidade para testes. | Cada FR/SR/NFR com critério de aceite e ID de teste (`T-FR-007-01`). Matriz em `docs/traceability.md` gerada pelo CI. |
| E3 | M | API interna entre módulos não definida. | Protocolo JSON por socket Unix entre UI e daemon, versionado, especificado na SDD v1.0 §10. |

---

## 4. Escopo proposto da v1.0

**Entra na v1.0**

1. Instalação por git (`install.sh`) no Raspberry Pi OS Lite 64-bit (Debian 13 "trixie"), quiosque com `cage`.
2. Serviço de integridade (`ExecStartPre`), baseline da release assinada + selo do dispositivo, modo desenvolvimento.
3. Daemon privilegiado + UI QML sem privilégios.
4. Calibração das portas (admin com PIN) e validação de topologia no boot.
5. Pre-check completo, incluindo energia, temperatura, relógio e serviços proibidos.
6. Política RO por udev, verificação contínua, falha de proteção.
7. Validação do TARGET (porta + identidade distinta + label + exFAT/ext4 + espaço).
8. Aquisição RAW (leitor próprio) e E01 (`ewfacquirestream`), SHA-256 obrigatório, MD5 opcional.
9. Tratamento de setores ilegíveis.
10. Verificação pós-aquisição.
11. Log JSONL encadeado, ancorado, cópia interna.
12. Relatório PDF (gerado pelo próprio Qt) + `session_metadata.json` + `hashes.txt`.
13. Ejeção segura e nova sessão.
14. Modo simulação e suíte de testes.

**Fica para v1.1 ou depois**

- Pausa/retomada.
- Assinatura do log por chave do aparelho.
- RAW segmentado e verificação por segunda leitura da SOURCE ligada por padrão.
- Secure boot e rootfs somente leitura.
- Atualização pela própria UI.
- Clonagem disco-a-disco, imagem de partição isolada, ddrescue multi-passadas.
- Outros idiomas além de pt-BR/en.

---

## 5. Perguntas para o Daniel

As respostas mudam partes da SDD. Onde não houver resposta, a SDD v1.0 segue a opção marcada como **(padrão)**.

1. **Tela:** qual é o modelo e a resolução da tela que está no Pi? (padrão: 10,1" 1920×1200 paisagem, como na v0.1.5)
2. **Sistema:** confirma Raspberry Pi OS Lite 64-bit (trixie) com `cage`? (padrão: sim)
3. **Idioma da UI:** pt-BR como padrão e inglês opcional? (padrão: sim)
4. **Armazenamento do sistema:** SD ou NVMe? (padrão: funciona com os dois, NVMe recomendado)
5. **Fonte e refrigeração:** o kit tem a fonte oficial de 27 W e o Active Cooler? (padrão: exigidos, com aviso se ausentes)
6. **Filesystems do TARGET:** exFAT e ext4 bastam? (padrão: sim)
7. **Licença do repositório:** alguma preferência (MIT, Apache-2.0, GPL-3.0)? O `libewf` é LGPL, o que não restringe a escolha porque ele é chamado como processo externo. (padrão: deixar sem licença até decidir)

### Respostas (29/11/2026)

- Tela: RTK CX101 10,1" 1920×1200 (medido no aparelho).
- Sistema: manter o Raspberry Pi OS com desktop já instalado, convertido para quiosque.
- Idioma: inglês por padrão, pt-BR opcional.
- Armazenamento: microSD 64 GB (medido).
- Fonte: ligada, modelo não informado. Ventoinha será instalada depois. Ambos ficam como riscos registrados (SDD §4.5).
- Filesystems do TARGET e licença: sem resposta; a SDD segue o padrão (exFAT/ext4; sem licença por enquanto).
