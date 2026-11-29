# FieldImager — Especificação de Software (SDD)

> **Versão:** 1.0.0-draft.3
> **Status:** rascunho para revisão (substitui "Portable Imager" v0.1.5)
> **Abordagem:** Spec-Driven Development
> **Plataforma-alvo:** Raspberry Pi 5 (16 GB) + Raspberry Pi OS 64-bit (Debian 13 "trixie", imagem com desktop já instalada, operada em modo quiosque) + tela touch RTK CX101 10,1" 1920×1200 em paisagem (HDMI)
> **Escopo de uso:** experimental, acadêmico, didático e técnico **não pericial**
> **Repositório:** https://github.com/devzeroo/FieldImager
> **Revisão que originou esta versão:** [`docs/review/2026-11-29-revisao-sdd-v0.1.5.md`](review/2026-11-29-revisao-sdd-v0.1.5.md)

---

## 0. Como ler este documento

- **"Deve"** indica requisito obrigatório da v1.0. **"Pode"** indica opção. **"Futuro"** indica item fora da v1.0.
- Requisitos têm ID estável: `FR-` funcional, `SR-` segurança, `NFR-` não funcional, `CHK-` checagem de pre-check, `EV-` evento de auditoria. IDs da v0.1.5 foram mantidos; IDs novos recebem numeração nova ou sufixo.
- Cada requisito tem critério de aceite e ao menos um teste com ID `T-<requisito>-NN` (ver §21).
- Nenhuma funcionalidade é implementada antes de estar descrita e aceita aqui. Mudanças entram por PR que altera este arquivo e o histórico (§26).

---

## 1. Visão do produto

O **FieldImager** é um appliance portátil de aquisição de mídias digitais baseado em Raspberry Pi 5, operado por uma interface touch dedicada em tela cheia.

O equipamento tem duas portas USB 3 externas, identificadas no gabinete:

- **SOURCE** (origem): sempre somente leitura.
- **TARGET** (destino): recebe a imagem. A escrita só é liberada quando a mídia está na porta física calibrada como TARGET **e** contém exatamente uma partição exFAT ou ext4 com o label **`DestinoForenseRW`** **e** passa nas demais validações.

O FieldImager gera imagens **RAW** (`.dd`) e **E01** (via `ewfacquirestream`), calcula **SHA-256** (MD5 opcional), verifica a imagem gravada, produz **log de auditoria encadeado** e **relatório de sessão**. Antes de qualquer operação, verifica a **baseline assinada (Ed25519)** do próprio software.

O FieldImager **não** substitui um write blocker de hardware e **não** alega certificação forense.

---

## 2. Princípios de projeto

| ID | Princípio | Resumo |
|---|---|---|
| P-1 | Fail-closed | Na dúvida, não escrever. Toda falha de identificação, verificação ou política resulta em RO e bloqueio. |
| P-2 | Identidade por porta física | SOURCE/TARGET são definidos pela topologia USB calibrada (`ID_PATH` + caminho sysfs), nunca por `/dev/sdX`. |
| P-3 | RO por padrão | Todo storage USB nasce RO no kernel. Só o TARGET validado recebe RW, e de forma individual. |
| P-4 | Label como segunda barreira | `DestinoForenseRW` nunca autoriza sozinho. Na SOURCE é ignorado. |
| P-5 | Sem automount, sem formatação | O sistema não monta a SOURCE e não formata nem rotula mídia alguma. |
| P-6 | Separação de privilégios | A UI não tem privilégio. Um daemon root, pequeno e auditável, detém dispositivos, estados e aquisição. |
| P-7 | Auditoria contínua e ancorada | Todo evento relevante vai para um log JSONL encadeado por SHA-256, cujo hash final é ancorado no relatório e na tela. |
| P-8 | Software verificável | A release é descrita por manifesto SHA-256 assinado com Ed25519; a chave privada nunca está no aparelho. |
| P-9 | Appliance-first | Liga direto na aplicação, opera só por toque, sem desktop. |
| P-10 | Desenvolvível fora do Pi | Todo o fluxo roda em modo simulação num PC Linux comum. |

---

## 3. Escopo da v1.0

### 3.1 Dentro

1. Instalação por `git clone` + `install.sh` (§20).
2. Quiosque: boot direto na UI com `cage` (Wayland).
3. Serviço de integridade pré-start e revalidação antes de operações críticas.
4. Daemon `fieldimagerd` (root) + UI `fieldimager-ui` (usuário sem privilégio).
5. Calibração de portas protegida por PIN de administrador.
6. Validação de topologia no boot.
7. Pre-check do sistema, incluindo energia, temperatura, relógio e serviços proibidos.
8. Política RO por udev e monitoramento contínuo da SOURCE.
9. Validação e liberação controlada do TARGET.
10. Aquisição RAW (leitor próprio) e E01 (`ewfacquirestream`).
11. SHA-256 obrigatório, MD5 opcional, calculados durante a leitura.
12. Tratamento de setores ilegíveis.
13. Verificação pós-aquisição.
14. Log JSONL encadeado, gravado internamente e copiado ao TARGET.
15. Relatório PDF + metadados JSON + `hashes.txt`.
16. Ejeção segura do TARGET e nova sessão.
17. UI em inglês (padrão) e pt-BR.
18. Modo simulação e suíte de testes automatizados.

### 3.2 Fora (futuro)

- Pausa/retomada da aquisição (v1.1).
- Assinatura do log/relatório por chave do aparelho (v1.1).
- RAW segmentado; segunda leitura da SOURCE habilitada por padrão (v1.1).
- Secure boot do Pi 5 e rootfs somente leitura (v1.2).
- Atualização pela UI.
- Clonagem disco-a-disco, imagem de partição isolada, recuperação multi-passadas.
- SATA/NVMe sem adaptador USB, aquisição de celulares, análise de conteúdo, multiusuário, nuvem.
- Certificação como write blocker.

---

## 4. Modelo de ameaça e limitações

### 4.1 O que o FieldImager protege

| Ameaça | Mitigação |
|---|---|
| Escrita acidental na SOURCE pelo sistema operacional (automount, montagem de RAID/LVM, fsck, journal replay) | RO no kernel via udev, pacotes removidos, serviços mascarados, sem montagem da SOURCE. |
| Inversão SOURCE/TARGET por erro do operador | Identidade por porta física calibrada + label obrigatório no TARGET. |
| Gravação em mídia errada no TARGET | Label `DestinoForenseRW` + porta TARGET + identidade distinta da SOURCE. |
| Alteração acidental ou por usuário sem root dos arquivos do software | Baseline SHA-256 assinada + arquivos root `0644/0755` + selo do dispositivo. |
| Alteração, remoção ou reordenação de eventos do log | Cadeia de hashes + ancoragem do hash final. |

### 4.2 O que o FieldImager **não** protege

- Atacante com root no aparelho: pode alterar verificador, chave pública e kernel. (Mitigação futura: secure boot.)
- Comandos enviados diretamente ao controlador USB/SATA por firmware de ponte ou por `SG_IO` de processo root fora do appliance. O módulo `sg` é bloqueado, mas um root pode carregá-lo.
- Comportamento interno do dispositivo de origem (wear leveling, TRIM interno de SSD, firmware).
- Áreas ocultas (HPA/DCO) atrás de pontes USB-SATA.
- Falsificação do label `DestinoForenseRW`: ele é barreira contra engano, não identidade criptográfica.

### 4.3 Limitações conhecidas

- A proteção é implementada por software e pelo sistema operacional.
- Não há isolamento elétrico equivalente a um bloqueador de hardware.
- Componentes do kernel ou drivers com privilégio podem, em tese, contornar controles de espaço de usuário.
- Logs íntegros demonstram os eventos observados pelo sistema, não a impossibilidade física de escrita.

### 4.4 Aviso exibido no produto

> **Appliance experimental de aquisição baseado em controles de software. A proteção da mídia de origem é implementada pelo sistema operacional e por monitoramento contínuo. Este dispositivo não é um bloqueador de escrita de hardware certificado.**

> *Experimental software-based acquisition appliance. Source protection is implemented by operating-system controls and continuous auditing. This device is not a certified hardware write blocker.*

O aviso aparece na tela inicial, no menu "Sobre" e no rodapé de todo relatório.

### 4.5 Riscos de hardware registrados (aparelho de referência)

| ID | Risco | Situação em 29/11/2026 | Mitigação na v1.0 |
|---|---|---|---|
| R-HW-1 | Fonte sem 5 A comprovados com `usb_max_current_enable=1` forçado | Fonte ligada, modelo não informado | CHK-012 avisa; `HEALTH_WARNING` em subtensão; relatório registra. Recomendado: fonte oficial 27 W ou disco com alimentação própria. |
| R-HW-2 | Sem refrigeração ativa (65,9 °C em repouso) | Ventoinha será instalada depois | CHK-013 avisa; throttling registrado no log e no relatório; alerta na tela a partir de 85 °C. |
| R-HW-3 | RTC sem bateria | Hora se perde sem rede | Confirmação de data/hora pelo operador em toda sessão (CHK-010). |
| R-HW-4 | Desktop instalado no sistema | Mantido por decisão | Conversão para quiosque e endurecimento (§12.2, §20.2), verificados no pre-check. |

---

## 5. Plataforma de referência

### 5.1 Hardware

| Item | Especificação v1.0 | Observação |
|---|---|---|
| SBC | Raspberry Pi 5, 16 GB | 4 e 8 GB devem funcionar; 16 GB é a referência de teste. |
| Fonte | Oficial 27 W USB-C (5,1 V / 5 A) | **Obrigatória para operação normal.** Com fonte menor, o firmware limita as portas USB a 600 mA no total (ver CHK-012). Forçar `usb_max_current_enable=1` sem fonte de 5 A tira esse limite e pode causar quedas de tensão no meio da aquisição. |
| Refrigeração | Active Cooler oficial ou equivalente | Aquisições longas levam o SoC a throttling sem dissipação ativa. Ainda não instalado no aparelho de referência (risco R-HW-2, §4.5). |
| Armazenamento do sistema | microSD ≥ 32 GB (referência atual: 64 GB) ou NVMe via HAT M.2 | Com microSD, preferir cartão A2 de alta resistência. Logs internos ficam em `/var/lib/fieldimager`. |
| RTC | RTC interno do Pi 5 + bateria recarregável (ML-2020/ML-2032 oficial) | Sem bateria, a hora se perde sem rede (ver CHK-010). |
| Tela | RTK CX101, 10,1", 1920×1200 a ~60 Hz, paisagem, HDMI-A-1 (área ativa ≈ 220×130 mm, ≈ 222 ppi). Touch USB `0416:c168` ("TSTP CTouch"), libinput, matriz identidade | A UI usa 1280×800 lógicos com `QT_SCALE_FACTOR=1.5`. O touch ocupa uma porta USB 2. |
| Portas externas | 2× USB 3 (azuis) do Pi 5, via extensões curtas até o painel | As duas USB 3 do Pi 5 estão em controladores xHCI diferentes no RP1, o que dá banda total para cada porta. |
| Portas internas | 2× USB 2 | Uma é usada pelo touch da tela. A outra pode receber teclado. Storage nelas é ignorado e mantido RO. |

Painel externo:

```text
┌──────────────────────────────────────────────────┐
│  ● SOURCE                              TARGET ●  │
│  [ USB 3 ]                            [ USB 3 ]  │
│  SOMENTE LEITURA                LEITURA/ESCRITA  │
└──────────────────────────────────────────────────┘
```

A SOURCE fica à **esquerda** e o TARGET à **direita** no painel. A UI repete essa disposição (§9.1).

### 5.1.1 Inventário do Pi de referência (28/11/2026, leitura sem alterações)

| Item | Medido | Consequência na SDD |
|---|---|---|
| Placa | Pi 5 Model B Rev 1.1, 16 GB | Confere com §5.1. |
| SO | Raspberry Pi OS **com desktop** (labwc + lightdm), Debian 13 trixie, arm64, kernel 6.18 | **Decisão (29/11): manter a imagem atual.** `install.sh` converte essa imagem para quiosque (§20.2); Lite continua suportado. |
| Tela | RTK CX101, HDMI-A-1, 1920×1200 a 61,5 Hz, paisagem | Resolução confirmada; escala 1,5. |
| Touch | USB `0416:c168` na porta `3-2` (USB 2 do controlador `xhci-hcd.1`) | Touch é HID, não storage; a regra RO não o afeta. Essa porta não pode ser calibrada como SOURCE/TARGET. |
| Boot | microSD 64 GB, ext4, sem NVMe | microSD é a referência da v1.0. |
| Energia | `usb_max_current_enable=1` forçado em `config.txt`; 5,04 V, sem throttling no momento | Não prova fonte de 5 A. CHK-012 passa a sinalizar o forçamento (§11, FR-019). |
| Refrigeração | Sem cooler detectado; 65,9 °C | Cooler obrigatório antes de aquisições longas (CHK-013). |
| RTC | Funciona, **sem bateria** | Confirmação de data/hora pelo operador em toda sessão (CHK-010) é essencial. |
| USB | Dois controladores (`xhci-hcd.0`, `xhci-hcd.1`), cada um com um bus USB 2 e um bus USB 3 | Cada conector USB 3 aparece em **dois** caminhos sysfs. A calibração registra os dois (FR-001A). |
| Pacotes presentes | `udisks2` (ativo), `gvfs`, `ntfs-3g`, `exfatprogs`, `python3` 3.13 | `udisks2` e `gvfs` entram na lista de remoção (já previsto em §12.2). |
| Pacotes ausentes | `mdadm`, `lvm2`, `ewf-tools`, PySide6, `sg3-utils`, `smartmontools`, `hdparm` | `ewf-tools` e PySide6 serão instalados; os demais continuam proibidos. |

### 5.2 Software base

| Componente | Escolha v1.0 |
|---|---|
| SO | Raspberry Pi OS 64-bit (Debian 13 "trixie"). Referência: a imagem **com desktop** já instalada, convertida para quiosque pelo `install.sh` (sem `lightdm`, alvo `multi-user.target`, automount desativado). A imagem Lite também é suportada. |
| Kernel | O da distribuição (referência: 6.18 `rpi-2712`) |
| Quiosque | `cage` (compositor Wayland de aplicação única) iniciado por unit systemd no `tty1` |
| Linguagem | Python 3 da distribuição (3.13 no trixie) |
| UI | PySide6 (Qt 6) com Qt Quick/QML e Qt Virtual Keyboard, pacotes `apt` |
| Dispositivos | `pyudev`, sysfs, `/proc/self/mountinfo`, `blkid`, `blockdev` |
| Criptografia | `python3-cryptography` (Ed25519), `hashlib` (SHA-256/MD5) |
| E01 | `ewf-tools` (`ewfacquirestream`, `ewfverify`, `ewfinfo`) |
| Filesystems do TARGET | `exfatprogs` (driver exFAT do kernel), `e2fsprogs` |
| PDF | `QPdfWriter`/`QTextDocument` do próprio Qt (sem dependência extra) |

**Regra de dependências:** a v1.0 não usa `pip`. Toda dependência vem do `apt` da distribuição, para que versões fiquem registradas por `dpkg` e o aparelho funcione sem rede após a instalação. Os nomes exatos dos pacotes estão em `system/packages.txt` e são validados pelo `install.sh`.

---

## 6. Arquitetura

### 6.1 Processos

```text
 ┌─────────────────────────── usuário: fieldimager (sem privilégio) ─┐
 │  fieldimager-ui (PySide6 + QML)                                   │
 │  só exibe estado e envia comandos; não abre dispositivos          │
 └───────────────▲───────────────────────────────┬───────────────────┘
                 │ eventos (push)                │ comandos
                 │   socket Unix /run/fieldimager/control.sock (§10)
 ┌───────────────┴───────────────────────────────▼───────────────────┐
 │  fieldimagerd (root, systemd)                                     │
 │  ┌──────────────────── Session Controller ──────────────────────┐ │
 │  │ máquina de estados · políticas · sessão · validação de cmds  │ │
 │  └───┬─────────────┬──────────────┬──────────────┬──────────────┘ │
 │      ▼             ▼              ▼              ▼                │
 │  Device        Protection     Imaging        Audit                │
 │  Manager       Engine         Engine         Engine               │
 │  udev/sysfs    RO/RW, mounts  leitor, RAW,   JSONL encadeado,     │
 │  topologia     monitoramento  E01, verify    relatório, export    │
 │      └─────────────┴──────┬───────┴──────────────┘                │
 │                           ▼                                       │
 │                 Integrity Service (biblioteca)                    │
 │                 manifesto + Ed25519 + selo do dispositivo         │
 │                 Health Monitor: energia, temperatura, relógio     │
 └───────────────────────────┬───────────────────────────────────────┘
                             ▼
     fieldimager-integrity.service (ExecStartPre, root, roda antes)
                             ▼
     Raspberry Pi OS em quiosque (udev rules, modprobe.d, serviços mascarados)
                             ▼
                      Raspberry Pi 5
```

### 6.2 Módulos (pacote Python `fieldimager`)

| Módulo | Responsabilidade | Roda em |
|---|---|---|
| `fieldimager.core` | Tipos, configuração, erros, relógio (wall + monotônico) | ambos |
| `fieldimager.daemon` | Entrada do `fieldimagerd`, servidor do socket, Session Controller, máquina de estados | daemon |
| `fieldimager.devices` | Enumeração udev, topologia, identidade, calibração | daemon |
| `fieldimager.protection` | Aplicação/verificação de RO, mounts, monitoramento, liberação do TARGET | daemon |
| `fieldimager.imaging` | Leitor da SOURCE, hashing, sink RAW, adaptador `ewfacquirestream`, verificação | daemon |
| `fieldimager.audit` | Log encadeado, catálogo de eventos, verificação da cadeia | daemon (+ CLI) |
| `fieldimager.report` | Relatório PDF, `session_metadata.json`, `hashes.txt`, pacote de sessão | daemon |
| `fieldimager.integrity` | Manifesto, assinatura, selo do dispositivo; CLI de pre-start | serviço + daemon |
| `fieldimager.health` | Energia, throttling, temperatura, RTC | daemon |
| `fieldimager.sim` | Backend simulado de dispositivos, energia e relógio | ambos (modo SIM) |
| `fieldimager.ui` | App PySide6, modelos Qt expostos ao QML, cliente do socket | UI |
| `fieldimager.ui/qml` | Telas, componentes e tema | UI |
| `fieldimager.tools` | `fieldimager-admin`, `fieldimager-verify-log`, `make-manifest`, `sign-manifest` | CLI |

Regra: `fieldimager.ui` **não** importa `devices`, `protection` nem `imaging`. A verificação é feita por teste de importação no CI.

---

## 7. Configuração e armazenamento

| Caminho | Dono / modo | Conteúdo |
|---|---|---|
| `/opt/fieldimager/` | root, `0755`/`0644` | Release instalada (código, QML, ferramentas). |
| `/opt/fieldimager/release/manifest.json` + `.sig` | root, `0644` | Baseline da release. |
| `/etc/fieldimager/release-pubkey.pem` | root, `0644` | Chave pública Ed25519 de release. |
| `/etc/fieldimager/fieldimager.toml` | root, `0644` | Configuração geral (label autorizado, idioma, limites). Coberta pelo selo. |
| `/etc/fieldimager/device.json` | root, `0600` | Calibração das portas e hash do PIN admin. Coberta pelo selo. |
| `/var/lib/fieldimager/seal.json` | root, `0600` | Selo do dispositivo (§16.4). |
| `/var/lib/fieldimager/sessions/<id>/` | root, `0700` | Cópia interna do log e metadados de cada sessão. |
| `/run/fieldimager/` | root, `0750`, grupo `fieldimager` | Socket de controle, ponto de montagem do TARGET, estado de integridade. |

Valores padrão de `fieldimager.toml`:

```toml
[target]
authorized_label = "DestinoForenseRW"
allowed_filesystems = ["exfat", "ext4"]
min_free_margin_mib = 64

[monitor]
interval_idle_s = 5
interval_acquiring_s = 2
summary_every_s = 60

[imaging]
block_size_mib = 4
bad_sector_limit = 4096        # setores ilegíveis antes de abortar
e01_segment_size = "2GiB"
e01_compression = "deflate:fast"

[ui]
language = "en"                # ou "pt_BR"
scale = "auto"                 # ou 1.0 / 1.5
```

---

## 8. Máquina de estados da sessão

### 8.1 Estados

| Estado | Significado | Tela |
|---|---|---|
| `BOOT` | Daemon iniciando, lendo resultado do integrity service | S0 |
| `UNTRUSTED` | Baseline ou selo inválidos. Aquisição bloqueada. Terminal até reboot/reinstalação. | X2 |
| `PRECHECK` | Executando checagens CHK-* | S1 |
| `TOPOLOGY_MISMATCH` | Portas calibradas não encontradas ou ambíguas. Tudo RO. | X3 |
| `NOT_CALIBRATED` | Aparelho sem `device.json`. Só o modo admin está disponível. | X3 |
| `WAIT_SOURCE` | Pre-check ok, aguardando mídia na SOURCE | S1 (estado final) |
| `VALIDATE_SOURCE` | Lendo identidade e verificando proteção da SOURCE | S2 |
| `WAIT_TARGET` | SOURCE validada, aguardando TARGET | S2 (estado final) |
| `VALIDATE_TARGET` | Revalidando SOURCE e validando TARGET | S3 |
| `TARGET_REJECTED` | TARGET presente mas recusado (label, fs, espaço, porta). Continua RO. | S3 (variante) |
| `ACQUISITION_OPTIONS` | TARGET montado RW; operador preenche opções | S4 |
| `READY_TO_ACQUIRE` | Opções válidas; resumo para confirmação | S5 |
| `ACQUIRING` | Lendo a SOURCE e gravando | S6 |
| `VERIFYING` | Verificando a imagem gravada | S6 (fase 2) |
| `FINALIZING` | Fechando log, gerando relatório, copiando para o TARGET | S6 (fase 3) |
| `COMPLETED` | Sessão encerrada com sucesso ou com divergência registrada | S7 |
| `EJECTED` | TARGET desmontado; seguro remover | S7 (estado final) |
| `ACQUISITION_ERROR` | Falha de leitura acima do limite, falha de escrita, processo E01 com erro | X4 |
| `PROTECTION_FAULT` | Perda de RO, montagem da SOURCE, identidade alterada, SOURCE em porta errada | X1 |
| `SESSION_COMPROMISED` | `PROTECTION_FAULT` ocorrido durante ou após o início da aquisição | X1 |
| `ABORTED` | Operador abortou | X4 (variante) |
| `ADMIN` | Menu administrativo (calibração, diagnóstico) | A1 |

### 8.2 Transições

| De | Evento / condição | Para |
|---|---|---|
| `BOOT` | integrity ok + selo ok | `PRECHECK` |
| `BOOT` | integrity falhou ou ausente | `UNTRUSTED` |
| `BOOT` | `device.json` ausente | `NOT_CALIBRATED` |
| `PRECHECK` | todos CHK obrigatórios ok | `WAIT_SOURCE` |
| `PRECHECK` | CHK-008 falhou (topologia) | `TOPOLOGY_MISMATCH` |
| `PRECHECK` | CHK obrigatório falhou | permanece em `PRECHECK` com botão "Repetir" |
| `WAIT_SOURCE` | storage na porta SOURCE | `VALIDATE_SOURCE` |
| `WAIT_SOURCE` | storage na porta TARGET antes da SOURCE | permanece; aviso "Conecte a origem primeiro". TARGET fica RO. |
| `VALIDATE_SOURCE` | todas as checagens da SOURCE ok | `WAIT_TARGET` |
| `VALIDATE_SOURCE` | checagem falhou | `PROTECTION_FAULT` |
| `WAIT_TARGET` | storage na porta TARGET | `VALIDATE_TARGET` |
| `WAIT_TARGET` / `VALIDATE_TARGET` / `TARGET_REJECTED` / `ACQUISITION_OPTIONS` | SOURCE removida | `WAIT_SOURCE` (evento `SOURCE_REMOVED`, sem falha) |
| `VALIDATE_TARGET` | TARGET aprovado e montado | `ACQUISITION_OPTIONS` |
| `VALIDATE_TARGET` | TARGET recusado | `TARGET_REJECTED` |
| `TARGET_REJECTED` | TARGET removido | `WAIT_TARGET` |
| `ACQUISITION_OPTIONS` | opções válidas, "Revisar" | `READY_TO_ACQUIRE` |
| `READY_TO_ACQUIRE` | "Voltar" | `ACQUISITION_OPTIONS` |
| `READY_TO_ACQUIRE` | "Iniciar" (pressionar e segurar 1,5 s) + revalidação de integridade e proteção ok | `ACQUIRING` |
| `ACQUIRING` | fim da leitura | `VERIFYING` |
| `ACQUIRING` | abortar confirmado | `ABORTED` |
| `ACQUIRING` / `VERIFYING` | erro de E/S acima do limite, TARGET removido, processo E01 com erro | `ACQUISITION_ERROR` |
| `VERIFYING` | verificação concluída (igual ou divergente) | `FINALIZING` |
| `FINALIZING` | relatório e log gravados | `COMPLETED` |
| `COMPLETED` | "Ejetar destino" | `EJECTED` |
| `EJECTED` / `ABORTED` / `ACQUISITION_ERROR` | "Nova sessão" | `PRECHECK` |
| qualquer estado com SOURCE presente, antes de `ACQUIRING` | violação de proteção | `PROTECTION_FAULT` |
| `ACQUIRING` / `VERIFYING` / `FINALIZING` / `COMPLETED` | violação de proteção | `SESSION_COMPROMISED` |
| `PROTECTION_FAULT` / `SESSION_COMPROMISED` | operador reconhece + SOURCE removida | `PRECHECK` (nova sessão) |
| `WAIT_SOURCE`, `NOT_CALIBRATED`, `TOPOLOGY_MISMATCH` | login admin com PIN | `ADMIN` |
| `ADMIN` | sair | `PRECHECK` |

### 8.3 Regras gerais

- **R-1.** Nenhuma etapa posterior é habilitada sem que os critérios da atual estejam satisfeitos.
- **R-2.** Toda transição gera o evento `STATE_CHANGED` com estado anterior, novo estado e motivo.
- **R-3.** O estado vive **só** no daemon. Se a UI reiniciar, ela reconecta e recebe o estado atual.
- **R-4.** Se o daemon reiniciar durante uma sessão, a sessão anterior é marcada `INTERRUPTED` no log interno e o novo daemon começa em `BOOT`. Imagem parcial é renomeada para `*.INCOMPLETA`.
- **R-5.** Em `PROTECTION_FAULT` e `SESSION_COMPROMISED`: a aquisição é interrompida (SIGTERM ao processo E01, fechamento do leitor), o TARGET recebe `sync` e é desmontado, a imagem parcial recebe sufixo `.INCOMPLETA`, o log e o relatório parcial são gravados internamente e, se possível, no TARGET. Não existe "continuar".

---

## 9. Interface do usuário

### 9.1 Linguagem visual

O redesenho de referência está em [`docs/ui/mockups.html`](ui/mockups.html). Princípios:

- **Tema escuro de instrumento**: fundo grafite-azulado, superfícies em camadas, alto contraste (texto ≥ 7:1 sobre o fundo; estados ≥ 4,5:1).
- **Cor tem significado fixo**, nunca decorativo:

| Token | Uso |
|---|---|
| `ok` (verde) | Checagem aprovada, proteção ativa |
| `warn` (âmbar) | Atenção, não bloqueia (ex.: fonte < 5 A) |
| `fault` (vermelho) | Bloqueio, falha de proteção |
| `source` (ciano) | Tudo que se refere à SOURCE |
| `target` (violeta) | Tudo que se refere ao TARGET |
| `action` (azul) | Botão de ação principal |

- **Estado em forma, não só em cor**: ícone + palavra + cor (ex.: cadeado fechado + "SOMENTE LEITURA").
- **Tipografia**: IBM Plex Sans para interface e IBM Plex Mono para hashes, nós de dispositivo e caminhos (pacote `fonts-ibm-plex`). Números com algarismos tabulares.
- **Escala**: layout em 1280×800 pixels lógicos. Em 1920×1200 usa `QT_SCALE_FACTOR=1.5`.
- **Toque**: alvo mínimo 56×56 lógicos (≈ 9,5 mm na tela de referência), espaçamento mínimo de 12 entre alvos. Botão principal com 72 de altura.
- **Ações destrutivas ou irreversíveis** ("Iniciar aquisição", "Abortar") usam **pressionar e segurar** (1,5 s) com anel de progresso, no lugar de diálogo de confirmação.

### 9.2 Estrutura fixa da tela

```text
┌──────────────────────────────────────────────────────────────┐
│ FieldImager  ① Sistema ② Origem ③ Destino ④ Opções ⑤ Aquisição ⑥ Fim │ 14:32 ⚡ 🌡 ✓ │  barra superior (64)
├──────────────────────────────────────────────────────────────┤
│                                                              │
│                    conteúdo da etapa                         │
│                                                              │
│  [Voltar]                                   [ Ação principal ] │
├──────────────────────────────────────────────────────────────┤
│ ● SOURCE  RO 🔒 Samsung T7 500 GB │ Proteção verificada há 1 s │ TARGET ● RW exFAT 1,8 TB livres │  trilho de portas (88)
└──────────────────────────────────────────────────────────────┘
```

- **Barra superior**: marca, etapas (concluída / atual / futura), relógio, indicadores de energia, temperatura e integridade. Toque longo no logotipo (3 s) abre o login admin.
- **Trilho de portas** (sempre visível): SOURCE à esquerda e TARGET à direita, como no painel físico. Mostra presença, modelo, capacidade, estado RO/RW e, no centro, o "batimento" da proteção (última verificação, cadeia de auditoria íntegra).
- **Ação principal** sempre no canto inferior direito; "Voltar" no inferior esquerdo.

### 9.3 Telas

| ID | Tela | Estado(s) | Conteúdo principal | Ação principal |
|---|---|---|---|---|
| S0 | Inicialização | `BOOT` | Logotipo, versão, progresso da verificação de integridade, aviso de uso | — |
| S1 | Verificação do sistema | `PRECHECK`, `WAIT_SOURCE` | Grupos: Software, Proteção USB, Hardware, Relógio. Cada CHK com ícone, nome e detalhe expansível. Confirmação de data/hora. | "Confirmar data e hora" / aguarda origem |
| S2 | Origem | `VALIDATE_SOURCE`, `WAIT_TARGET` | Cartão do dispositivo (modelo, serial, capacidade, setor, transporte, partições e filesystems lidos sem montar), lista de checagens, porta física | aguarda destino |
| S3 | Destino | `VALIDATE_TARGET`, `TARGET_REJECTED` | Bloco "Origem continua protegida" + bloco "Destino": porta, label, filesystem, espaço livre vs. necessário. Na rejeição, motivo em destaque e como corrigir. | "Continuar para opções" |
| S4 | Opções | `ACQUISITION_OPTIONS` | Formato (RAW/E01) em cartões grandes, hash (SHA-256 fixo, MD5 opcional), compressão E01, caso, evidência, operador (lista salva), descrição, notas, nome gerado | "Revisar" |
| S5 | Revisão | `READY_TO_ACQUIRE` | Resumo: origem → destino, formato, tamanho, tempo estimado, campos do caso | "Iniciar aquisição" (segurar) |
| S6 | Aquisição | `ACQUIRING`, `VERIFYING`, `FINALIZING` | Progresso grande, fases (Leitura → Verificação → Finalização), bytes, velocidade (gráfico), decorrido, ETA, setores ilegíveis, hash parcial, temperatura, eventos recentes | "Abortar" (segurar) |
| S7 | Concluído | `COMPLETED`, `EJECTED` | Resultado (verificado / divergente), arquivo, tamanho, duração, SHA-256 e MD5 em grupos de 4, hash final do log, estado final da SOURCE | "Ejetar destino", depois "Nova sessão" |
| X1 | Falha de proteção | `PROTECTION_FAULT`, `SESSION_COMPROMISED` | Tela vermelha inteira: o que foi detectado, quando, o que o sistema já fez, o que o operador deve fazer | "Reconhecer" (segurar) |
| X2 | Software não confiável | `UNTRUSTED` | Motivo (assinatura, arquivo divergente, selo), detalhes de diagnóstico, instrução de reinstalação | — |
| X3 | Portas não reconhecidas | `TOPOLOGY_MISMATCH`, `NOT_CALIBRATED` | Associação esperada vs. encontrada, instrução para chamar o administrador | "Entrar como administrador" |
| X4 | Aquisição interrompida | `ACQUISITION_ERROR`, `ABORTED` | Causa, progresso atingido, arquivos parciais, log preservado | "Ejetar destino", "Nova sessão" |
| A1 | Administração | `ADMIN` | Calibração das portas (assistente em 3 passos), diagnóstico, exportar log interno, idioma, desligar | conforme passo |

### 9.4 Textos

- Mensagens dizem **o que aconteceu e o que fazer**. Ex.: "O destino não tem o label DestinoForenseRW. Formate e rotule a mídia em outro computador e conecte de novo."
- A UI é escrita em inglês (texto-fonte das strings). A tradução pt-BR fica em arquivo Qt (`.ts`) e é escolhida em `fieldimager.toml` ou no menu admin. O relatório PDF segue o idioma da UI.
- Códigos de evento, estados e CHK aparecem em fonte mono nos detalhes, sempre em inglês, para casar com o log.

### 9.5 Entrada de texto

- Qt Virtual Keyboard com layouts en-US e pt-BR (acentos), abre ao focar um campo.
- Operadores salvos (até 20, em `fieldimager.toml`) aparecem como chips.
- Nome do arquivo é gerado: `<caso>_<evidência>_<AAAAMMDD-HHMMSS>` (caracteres fora de `[A-Za-z0-9._-]` viram `_`), editável.
- Teclado USB numa porta USB 2 interna também funciona.

---

## 10. Interface interna UI ↔ daemon

### 10.1 Transporte

- Socket Unix `SOCK_STREAM` em `/run/fieldimager/control.sock`, modo `0660`, grupo `fieldimager`.
- O daemon confere `SO_PEERCRED`: aceita apenas o UID do usuário `fieldimager` e root.
- Mensagens JSON, uma por linha (`\n`), UTF-8, máximo 64 KiB.
- Campo `v` = versão do protocolo (1). Versão diferente → erro `PROTOCOL_VERSION`.

### 10.2 Mensagens

```json
{"v":1,"type":"cmd","id":17,"cmd":"set_options","args":{"format":"E01","md5":true}}
{"v":1,"type":"result","id":17,"ok":true,"data":{}}
{"v":1,"type":"result","id":18,"ok":false,"error":{"code":"INVALID_STATE","message":"..."}}
{"v":1,"type":"event","topic":"state","data":{"state":"ACQUIRING","since":"..."}}
{"v":1,"type":"event","topic":"progress","data":{"bytes":123,"total":456,"rate_bps":3.1e8}}
```

### 10.3 Comandos

| Comando | Estados válidos | Efeito |
|---|---|---|
| `hello` | qualquer | Retorna versão, idioma, snapshot completo do estado |
| `rerun_precheck` | `PRECHECK` | Executa CHK-* de novo |
| `confirm_clock` | `PRECHECK` | `{"confirmed":true}` ou `{"reported_offset_s":N}`; registra `CLOCK_CONFIRMED` |
| `set_options` | `ACQUISITION_OPTIONS` | Valida e guarda opções; retorna erros por campo |
| `review` | `ACQUISITION_OPTIONS` | Vai para `READY_TO_ACQUIRE` |
| `back` | `READY_TO_ACQUIRE` | Volta para `ACQUISITION_OPTIONS` |
| `start_acquisition` | `READY_TO_ACQUIRE` | Revalida integridade e proteção, inicia |
| `abort` | `ACQUIRING`, `VERIFYING` | Aborta |
| `acknowledge_fault` | `PROTECTION_FAULT`, `SESSION_COMPROMISED` | Registra reconhecimento |
| `eject_target` | `COMPLETED`, `ABORTED`, `ACQUISITION_ERROR`, `ACQUISITION_OPTIONS`, `READY_TO_ACQUIRE` | `sync`, desmonta, volta TARGET a RO |
| `new_session` | `EJECTED`, `ABORTED`, `ACQUISITION_ERROR`, falhas reconhecidas | Vai para `PRECHECK` |
| `admin_login` | `WAIT_SOURCE`, `NOT_CALIBRATED`, `TOPOLOGY_MISMATCH` | `{"pin":"..."}`; 5 erros → bloqueio de 5 min |
| `calibrate_begin` / `calibrate_capture` / `calibrate_save` / `calibrate_cancel` | `ADMIN` | Assistente de calibração (§11, FR-001A) |
| `export_internal_logs` | `ADMIN` com TARGET montado | Copia logs internos ao TARGET |
| `shutdown` / `reboot` | `WAIT_SOURCE`, `EJECTED`, `ADMIN` | Desliga/reinicia |

Tópicos de evento: `state`, `checks`, `source`, `target`, `progress`, `protection` (batimento), `audit_tail` (últimos eventos), `health`, `alert`.

O daemon nunca confia em dados vindos da UI: caminhos são sempre construídos pelo daemon a partir do ponto de montagem do TARGET e de nomes sanitizados.

---

## 11. Requisitos funcionais

### FR-001 — Identificação física da porta SOURCE

O sistema deve identificar a mídia na porta física configurada como SOURCE independentemente do nome `/dev/sdX`, usando `ID_PATH` e o caminho sysfs do dispositivo USB pai.

**Aceite:**
- a porta continua sendo SOURCE após reboot e após mudança na ordem de conexão;
- a troca de `/dev/sda` para `/dev/sdb` não altera a função;
- o log registra a identidade física da porta e o nó transitório.

### FR-001A — Calibração das portas físicas

Assistente no modo admin: (1) "Conecte um pendrive qualquer na porta **SOURCE**" → captura `ID_PATH` e os caminhos sysfs do conector; (2) idem para **TARGET**; (3) resumo e "Salvar". Resultado em `/etc/fieldimager/device.json` e novo selo do dispositivo.

**Aceite:**
- exige captura separada das duas portas;
- recusa o mesmo caminho para as duas funções;
- cada conector USB 3 do Pi 5 aparece em dois caminhos: um no bus USB 3 e outro no bus USB 2 do mesmo controlador. A calibração registra **os dois**, usando o link `peer` da porta no sysfs (`.../usbN-portM/peer`) para achar o par, e não precisa que o pendrive seja conectado duas vezes;
- um dispositivo que enumera pelo caminho USB 2 de um conector calibrado continua sendo reconhecido como aquela porta, com aviso de velocidade reduzida (`PORT_LINK_USB2`);
- recusa conector sem par USB 3 (portas só USB 2, como a do touch) com aviso, a não ser que o admin confirme;
- associação preservada após reboot;
- toda alteração gera `PORTS_CALIBRATED` com valores anteriores e novos, e exige PIN admin;
- o pendrive de calibração é tratado como SOURCE (RO) durante a captura.

Formato de `device.json`:

```json
{
  "schema": 1,
  "calibrated_at": "2026-12-02T10:14:03-03:00",
  "ports": {
    "SOURCE": {
      "controller": "xhci-hcd.0",
      "id_path": "platform-xhci-hcd.0-usb-0:1:1.0",
      "sysfs_ports": {
        "usb3": "/sys/devices/platform/axi/1000120000.pcie/1f00200000.usb/xhci-hcd.0/usb2/2-1",
        "usb2": "/sys/devices/platform/axi/1000120000.pcie/1f00200000.usb/xhci-hcd.0/usb1/1-1"
      }
    },
    "TARGET": {
      "controller": "xhci-hcd.1",
      "id_path": "platform-xhci-hcd.1-usb-0:1:1.0",
      "sysfs_ports": {
        "usb3": "/sys/devices/platform/axi/1000120000.pcie/1f00300000.usb/xhci-hcd.1/usb4/4-1",
        "usb2": "/sys/devices/platform/axi/1000120000.pcie/1f00300000.usb/xhci-hcd.1/usb3/3-1"
      }
    }
  },
  "admin_pin": {"kdf": "scrypt", "n": 32768, "r": 8, "p": 1, "salt": "…", "hash": "…"}
}
```

(Valores ilustrativos. Os reais são capturados no aparelho e registrados na §24.)

### FR-001B — Validação de topologia no boot

No pre-check, o daemon confere se os caminhos sysfs das portas calibradas existem e correspondem a controladores xHCI ativos.

**Aceite:**
- compatível: segue;
- ausente, divergente ou ambíguo: `USB_TOPOLOGY_MISMATCH`, estado `TOPOLOGY_MISMATCH`, todos os storages RO, TARGET RW bloqueado;
- a tela X3 mostra a associação esperada e o que foi encontrado;
- evento registrado.

### FR-001C — Storage em porta não calibrada

Storage conectado a qualquer porta que não seja SOURCE ou TARGET (ex.: USB 2 internas) permanece RO, não é usado e gera `UNAUTHORIZED_PORT_DEVICE` (WARNING). A UI mostra um aviso discreto.

### FR-002 — RO por padrão

Todo dispositivo de bloco `sd*` cujo pai seja USB deve estar RO no kernel (disco e partições) desde o evento udev `add`, até liberação explícita do TARGET (FR-006A). Mecanismo em §12.

### FR-003 — Sem automount

Nenhum storage USB é montado automaticamente. `udisks2` não está instalado; nenhuma entrada de `fstab`/automount do systemd refere-se a USB. Verificado por CHK-004.

### FR-004 — Verificação contínua da SOURCE

A proteção da SOURCE é verificada na inserção, por evento udev, por mudança em `/proc/self/mountinfo`, periodicamente (5 s fora de aquisição, 2 s durante), imediatamente antes de iniciar, durante e depois da aquisição. Itens verificados em §12.3.

### FR-005 — Identificação do TARGET

O TARGET deve estar na porta TARGET calibrada e ter identidade (§12.4) diferente da SOURCE.

### FR-006 — Validação do TARGET por label

O TARGET deve ter **exatamente uma** partição (ou filesystem sem tabela de partição) com label igual, byte a byte, a `authorized_label` (padrão `DestinoForenseRW`), lido por `blkid` sem montar.

**Aceite:** sem label correto, o TARGET continua RO e a UI mostra o motivo e como corrigir. Duas ou mais partições com o label também são recusadas.

### FR-006A — Liberação controlada de escrita

Só após **porta TARGET + identidade distinta + label + filesystem permitido + espaço suficiente + integridade revalidada**, o daemon:

1. executa `blockdev --setrw` no disco do TARGET e na partição autorizada;
2. monta a partição em `/run/fieldimager/target` com `rw,nosuid,nodev,noexec,noatime`;
3. registra `TARGET_RW_GRANTED`.

As demais partições do TARGET continuam sem montagem.

### FR-006B — Filesystems do TARGET

Aceitos: `exfat`, `ext4`. Outros (`vfat`, `ntfs`, `btrfs`, etc.) → `TARGET_FS_UNSUPPORTED`, com a mensagem "Use exFAT ou ext4".

### FR-006C — Espaço suficiente

Espaço livre ≥ tamanho da SOURCE + `min_free_margin_mib`, para RAW e E01. Caso contrário `TARGET_INSUFFICIENT_SPACE`, mostrando necessário e disponível.

### FR-006D — Ejeção segura

`eject_target`: `sync`, `umount`, `blockdev --setro` no TARGET, `TARGET_EJECTED`. A UI mostra "Pode remover o destino" só depois do sucesso. Remoção física do TARGET montado gera `TARGET_REMOVED_UNSAFE` (ERROR).

### FR-007 — Aquisição RAW

Imagem bit a bit do dispositivo inteiro da SOURCE para `<nome>.dd` no TARGET, pelo pipeline da §14.

### FR-008 — Aquisição E01

Imagem E01 por `ewfacquirestream`, que recebe o fluxo do leitor pela entrada padrão (§14.4). A integração fica atrás da interface `ImageSink` para permitir troca futura por libewf/pyewf.

**Aceite:**
- E01 selecionável na S4;
- processo iniciado só após todas as validações;
- dados vêm exclusivamente do leitor da SOURCE validada;
- saída exclusivamente no ponto de montagem do TARGET;
- progresso, erros e término refletidos na UI e no log;
- versão do `ewfacquirestream`, linha de comando efetiva e código de saída registrados.

### FR-009 — Hash

SHA-256 sempre, MD5 opcional, calculados sobre o fluxo lido da SOURCE durante a aquisição (uma passada).

### FR-009A — Verificação pós-aquisição

- RAW: reler o arquivo `.dd` do TARGET, calcular SHA-256 (e MD5 se ativo) e comparar.
- E01: `ewfverify` com cálculo de SHA-256/MD5 sobre os dados; comparar com o hash da leitura e com o hash armazenado no E01.
- Resultado `VERIFIED` (iguais) ou `MISMATCH` (diferentes). `MISMATCH` não apaga nada; é destacado em vermelho na S7 e no relatório.
- Futuro: segunda leitura da SOURCE opcional.

### FR-009B — Setores ilegíveis

Em erro de leitura de um bloco: reler setor a setor (setor lógico da SOURCE), até 2 tentativas por setor; setores que falharem são preenchidos com zeros. Cada faixa é registrada em `READ_ERROR_RANGE` e listada no relatório. Ao ultrapassar `bad_sector_limit`, `ACQUISITION_ERROR`. Os hashes refletem o fluxo entregue (com zeros), e o relatório diz isso explicitamente.

### FR-010 — Progresso

Bytes processados, total, percentual, velocidade instantânea (média móvel de 5 s) e média, decorrido, ETA, fase atual. Atualização da UI a cada 500 ms.

### FR-010A — Abortar

"Abortar" (segurar 1,5 s) interrompe leitor e processo E01, preserva arquivos parciais com sufixo `.INCOMPLETA`, grava log e relatório parcial, vai para `ABORTED`.

### FR-011 — Relatório de sessão

PDF + JSON conforme §17, gerados no `FINALIZING` e também em `ABORTED`, `ACQUISITION_ERROR` e falhas de proteção.

### FR-012 — Exportação da auditoria

O log `audit_log.jsonl` e seu `audit_log.sha256` são copiados ao TARGET no fim da sessão. Cópia interna permanece em `/var/lib/fieldimager/sessions/<id>/`.

### FR-013 — Verificação da baseline de software

Ver §16. Antes de liberar o fluxo, todos os arquivos do manifesto devem ter SHA-256 igual ao esperado.

### FR-014 — Assinatura do manifesto

`manifest.json` assinado com Ed25519 (`manifest.sig`). Verificação apenas com `/etc/fieldimager/release-pubkey.pem`. Qualquer alteração → `UNTRUSTED`.

### FR-015 — Pre-check independente

`fieldimager-integrity.service` (oneshot, root) roda antes do daemon e grava o resultado em `/run/fieldimager/integrity.json`. O daemon é `Requires=` e `After=` desse serviço e, ao iniciar, confere o resultado e o refaz internamente.

### FR-016 — Revalidação antes de operações críticas

Revalidar baseline + selo antes de: liberar TARGET RW, iniciar aquisição, gerar relatório final.

### FR-017 — Baseline registrada na sessão

Registrar versão, hash do manifesto, status da assinatura, número de arquivos verificados, divergências, hash do selo, modo (release/dev) e lista de pacotes relevantes com versão (`dpkg-query`).

### FR-018 — Arquivos cobertos pela baseline

Ver §16.2.

### FR-019 — Pre-check do sistema

O pre-check executa as checagens abaixo. **Bloqueante** impede seguir; **aviso** permite seguir e é registrado.

| ID | Checagem | Tipo |
|---|---|---|
| CHK-001 | Resultado do integrity service = `TRUSTED` (ou `DEV`) | bloqueante |
| CHK-002 | Selo do dispositivo válido | bloqueante |
| CHK-003 | Regra udev `10-fieldimager-ro.rules` carregada e íntegra | bloqueante |
| CHK-004 | Automount ausente: `udisks2` não instalado, nenhuma unit `.automount`/`.mount` para USB | bloqueante |
| CHK-005 | Serviços proibidos ausentes ou mascarados (§12.2) | bloqueante |
| CHK-006 | Módulo `sg` não carregado e bloqueado em `modprobe.d` | bloqueante |
| CHK-007 | Nenhum storage presente nas portas SOURCE/TARGET no início (se houver: "Remova as mídias e toque em Repetir") | bloqueante |
| CHK-008 | Topologia das portas calibradas compatível (FR-001B) | bloqueante |
| CHK-009 | Armazenamento interno gravável com ≥ 1 GiB livre para logs | bloqueante |
| CHK-010 | RTC presente; data ≥ data de build da release; operador confirma data/hora | bloqueante (confirmação) |
| CHK-011 | `ewfacquirestream` e `ewfverify` presentes e na versão do manifesto | bloqueante para E01 |
| CHK-012 | Fonte com 5 A detectada pelo firmware e sem subtensão (`get_throttled`). Se `usb_max_current_enable=1` estiver forçado em `config.txt` sem fonte de 5 A detectada, o aviso diz isso explicitamente | aviso |
| CHK-013 | Temperatura do SoC < 70 °C, sem throttling ativo e ventoinha do Active Cooler detectada (`cooling_fan`) | aviso |
| CHK-014 | Modo desenvolvimento (build não assinada) | aviso permanente |

### FR-020 — Monitoramento de saúde

Durante a aquisição, a cada 5 s: temperatura, `get_throttled` e tensão. Subtensão ou throttling geram `HEALTH_WARNING` no log e ícone âmbar na barra superior. Temperatura ≥ 85 °C gera alerta na tela.

### FR-021 — Nova sessão

Após `EJECTED`, `ABORTED`, `ACQUISITION_ERROR` ou falha reconhecida, "Nova sessão" volta ao `PRECHECK` com novo `session_id`. Operador e caso da sessão anterior são sugeridos.

### FR-022 — Modo simulação

Com `FIELDIMAGER_SIM=1`, o daemon usa `fieldimager.sim`: portas, dispositivos (arquivos de imagem como SOURCE, diretório como TARGET), energia, temperatura e relógio simulados, com cenários roteirizáveis (`sim/scenarios/*.toml`: inserção, remoção, perda de RO, setor ilegível, label errado). A UI não sabe que está em simulação, exceto por uma faixa "SIMULAÇÃO".

---

## 12. Proteção da SOURCE (mecanismo Linux)

### 12.1 Regra udev de RO

`/etc/udev/rules.d/10-fieldimager-ro.rules`:

```udev
# FieldImager: todo bloco sd* com pai USB nasce somente leitura.
# Usa SUBSYSTEMS=="usb" (percorre os pais) porque ID_BUS só existe após 60-persistent-storage.
ACTION=="add|change", SUBSYSTEM=="block", KERNEL=="sd*", SUBSYSTEMS=="usb", \
  RUN+="/usr/sbin/blockdev --setro $devnode", \
  ENV{UDISKS_IGNORE}="1", ENV{UDISKS_AUTO}="0", ENV{FIELDIMAGER_RO}="1"
```

O número `10-` faz a regra rodar antes das regras de armazenamento padrão (`60-`). O daemon **reaplica** `BLKROSET` ao receber o evento e confere o resultado.

### 12.2 Endurecimento do sistema

O `install.sh` deve:

- **remover**: `mdadm`, `lvm2`, `multipath-tools`, `fwupd`, `smartmontools`, `bcache-tools`, `packagekit`;
- **`udisks2` e `gvfs*`**: remover quando isso não arrastar pacotes do desktop. Na imagem com desktop, onde `apt` removeria dependentes, **mascarar** `udisks2.service` e os volume monitors do `gvfs`, desativar o automount do `pcmanfm` e manter a regra udev com `UDISKS_IGNORE=1`. CHK-004/CHK-005 aceitam "removido" ou "mascarado e inativo";
- **mascarar** quaisquer units remanescentes dos pacotes acima;
- criar `/etc/modprobe.d/fieldimager.conf` com `blacklist sg` e `install sg /bin/false`;
- garantir que nenhum `fstab` ou unit de montagem referencie dispositivos USB;
- desabilitar `systemd-gpt-auto-generator` (`systemd.gpt_auto=0` em `cmdline.txt`).

A lista é verificada por CHK-005 contra `system/forbidden-packages.txt`.

### 12.3 Verificações da SOURCE

A cada verificação (FR-004), para o disco e **cada partição**:

1. dispositivo continua na porta SOURCE (caminho sysfs do pai USB);
2. `/sys/block/<disco>/ro == 1` e `/sys/block/<disco>/<part>/ro == 1`;
3. `BLKROGET == 1` no nó aberto `O_RDONLY` pelo daemon;
4. nenhuma entrada em `/proc/self/mountinfo` com `major:minor` do disco ou de suas partições;
5. identidade inalterada (§12.4);
6. nenhum holder em `/sys/block/<disco>/holders` (dm, md, loop).

Qualquer falha → `PROTECTION_FAULT` ou `SESSION_COMPROMISED` (§8.3 R-5). A SOURCE é aberta só com `O_RDONLY | O_CLOEXEC` e nunca com `O_RDWR`, `O_WRONLY` ou `SG_IO` (SR-001).

### 12.4 Identidade de dispositivo

`identity = { id_path, id_serial_short | "UNKNOWN", vendor, model, size_sectors, logical_sector_size, physical_sector_size }`

Mudança de qualquer campo durante a sessão: `SOURCE_IDENTITY_CHANGED`. "Mesmo dispositivo" (SR-006) compara `id_serial_short` (se ambos conhecidos) + `vendor` + `model` + `size_sectors`; em dúvida, trata como mesmo e recusa.

---

## 13. TARGET

Fluxo de validação, nesta ordem, cada passo registrado:

1. porta TARGET calibrada (`TARGET_DETECTED`);
2. disco RO pela regra udev (verifica);
3. identidade distinta da SOURCE (SR-006);
4. `blkid -p` em cada partição, sem montar: encontrar exatamente uma com `LABEL=authorized_label` (`TARGET_LABEL_READ`);
5. filesystem permitido (FR-006B);
6. `fsck` **não** é executado; se o filesystem estiver marcado como sujo, recusar com `TARGET_FS_DIRTY` ("Verifique a mídia em outro computador");
7. revalidar integridade (FR-016);
8. `setrw` + montagem (FR-006A);
9. espaço livre (FR-006C) — se insuficiente, desmontar, voltar a RO e recusar;
10. criar diretório da sessão `FI_<AAAAMMDD-HHMMSS>_<sessão-curta>/` e testar escrita com arquivo temporário.

---

## 14. Imaging Engine

### 14.1 Pipeline

```text
 SOURCE (/dev/sdX, O_RDONLY)
        │ leitor: blocos de 4 MiB, posix_fadvise(SEQUENTIAL)
        ▼
  ┌───────────┐   fila limitada (8 blocos)   ┌──────────────┐
  │  Reader   │ ───────────────────────────▶ │   Hasher     │ SHA-256 (+MD5)
  │  thread   │                              │   thread     │
  └───────────┘                              └──────┬───────┘
     erros → re-leitura setor a setor               │ fila limitada
                                                    ▼
                                             ┌──────────────┐
                                             │  ImageSink   │
                                             │  RawSink     │→ <nome>.dd  (fsync a cada 1 GiB)
                                             │  E01Sink     │→ stdin do ewfacquirestream
                                             └──────────────┘
```

- `hashlib` libera o GIL em blocos grandes; o Cortex-A76 do Pi 5 tem extensões criptográficas ARMv8, então SHA-256 não é o gargalo esperado.
- Checkpoint `ACQ_CHECKPOINT` no log a cada 5% e a cada 60 s: bytes, hash parcial do bloco atual (não do total), velocidade, temperatura.

### 14.2 Interface `ImageSink`

```python
class ImageSink(Protocol):
    def open(self, session: Session, opts: AcquisitionOptions) -> None: ...
    def write(self, block: memoryview) -> None: ...
    def close(self) -> SinkResult: ...        # caminhos, tamanho, código de saída
    def abort(self) -> None: ...
    def verify(self, expected: Hashes) -> VerifyResult: ...
```

### 14.3 RawSink

Escreve sequencialmente em `<nome>.dd.part`; ao final faz `fsync`, renomeia para `<nome>.dd`. Em aborto/erro, renomeia para `<nome>.dd.INCOMPLETA`.

### 14.4 E01Sink

Linha de comando de referência (validar flags contra a versão do trixie na implementação):

```text
ewfacquirestream -t <alvo>/<nome> -f encase6 -c deflate:fast -S 2GiB \
  -B <tamanho_em_bytes> -P <setor_lógico> -m fixed -M physical -d sha256 \
  -C "<caso>" -E "<evidência>" -e "<examinador>" -D "<descrição>" -N "<notas>" -q
```

- `stdin` recebe o fluxo do leitor; `stdout`/`stderr` capturados linha a linha e registrados (`E01_TOOL_OUTPUT`, amostrados).
- Campos de texto são passados como argumentos separados (sem shell), limitados a 256 caracteres e sem caracteres de controle.
- Código de saída ≠ 0 → `ACQUISITION_ERROR`.
- Verificação por `ewfverify -d sha256 <nome>.E01`.

### 14.5 Desempenho esperado

| Cenário | Meta (NFR-007) |
|---|---|
| RAW, SSD USB 3 → SSD USB 3 | ≥ 150 MB/s sustentado |
| E01 `deflate:fast`, mesma combinação | ≥ 60 MB/s sustentado |
| Pendrive USB 2 | limitado pela mídia |

---

## 15. Auditoria

### 15.1 Formato do evento

JSON Lines (`audit_log.jsonl`), um evento por linha:

```json
{"seq":42,"ts":"2026-12-02T13:40:13.512-03:00","mono_ns":91233451200,"session":"01JE…","event":"SOURCE_STATE_CHECK","sev":"INFO","state":"ACQUIRING","port":"SOURCE","dev":"/dev/sda","id_path":"platform-xhci-hcd.0-usb-0:1:1.0","data":{"ro":true,"parts_ro":[true,true],"mounted":false,"holders":0},"prev":"9f2c…","hash":"c1d7…"}
```

- `session`: ULID.
- `sev`: `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`.
- `ts`: ISO 8601 com milissegundos e offset; `mono_ns`: `CLOCK_MONOTONIC`.

### 15.2 Encadeamento

```text
genesis   = SHA256("FieldImager/audit/v1/" + session)
canon(e)  = JSON de e sem o campo "hash", chaves ordenadas, separadores (",", ":"), UTF-8, ensure_ascii=false
hash(e_n) = SHA256( hex(prev_n) + canon(e_n) )      com prev_1 = genesis, prev_n = hash(e_{n-1})
```

- `fieldimager-verify-log audit_log.jsonl` verifica a cadeia, sequência contínua e o hash final informado.
- Eventos `CRITICAL` e mudanças de estado são gravados com `fsync` imediato; os demais, a cada 1 s.

### 15.3 Ancoragem do final

Para detectar truncamento, o hash do último evento (`SESSION_CLOSED`) é:

1. gravado em `audit_log.sha256` (junto com o SHA-256 do arquivo inteiro);
2. impresso no relatório PDF;
3. mostrado na S7 em grupos de 4 caracteres, com os primeiros 16 em destaque para anotação;
4. guardado na cópia interna da sessão.

### 15.4 Catálogo de eventos (v1.0)

| Grupo | Eventos |
|---|---|
| Sistema | `APP_START`, `DAEMON_START`, `UI_CONNECTED`, `UI_DISCONNECTED`, `SHUTDOWN_REQUESTED` |
| Sessão | `SESSION_OPENED`, `SESSION_CLOSED`, `SESSION_INTERRUPTED`, `STATE_CHANGED` |
| Integridade | `INTEGRITY_RESULT`, `INTEGRITY_REVALIDATED`, `INTEGRITY_FAILURE`, `SEAL_VERIFIED`, `SEAL_FAILURE`, `DEV_MODE_ACTIVE` |
| Pre-check | `PRECHECK_ITEM`, `PRECHECK_RESULT`, `CLOCK_CONFIRMED`, `USB_TOPOLOGY_MISMATCH` |
| Dispositivos | `DEVICE_ADDED`, `DEVICE_REMOVED`, `DEVNODE_CHANGED`, `UNAUTHORIZED_PORT_DEVICE`, `SOURCE_REMOVED` |
| Proteção | `RO_APPLIED`, `SOURCE_STATE_CHECK`, `SOURCE_STATE_SUMMARY`, `MOUNT_EVENT`, `SOURCE_RW_DETECTED`, `SOURCE_MOUNT_DETECTED`, `SOURCE_IDENTITY_CHANGED`, `SOURCE_HOLDER_DETECTED`, `PROTECTION_FAULT` |
| TARGET | `TARGET_DETECTED`, `TARGET_LABEL_READ`, `TARGET_REJECTED`, `TARGET_FS_UNSUPPORTED`, `TARGET_FS_DIRTY`, `TARGET_INSUFFICIENT_SPACE`, `TARGET_RW_GRANTED`, `TARGET_MOUNTED`, `TARGET_EJECTED`, `TARGET_REMOVED_UNSAFE` |
| Aquisição | `ACQ_OPTIONS_SET`, `ACQ_STARTED`, `ACQ_CHECKPOINT`, `READ_ERROR_RANGE`, `WRITE_ERROR`, `E01_TOOL_STARTED`, `E01_TOOL_OUTPUT`, `E01_TOOL_EXITED`, `ACQ_FINISHED`, `ACQ_ABORTED`, `ACQ_ERROR` |
| Verificação | `VERIFY_STARTED`, `VERIFY_RESULT` |
| Saúde | `HEALTH_SAMPLE`, `HEALTH_WARNING` |
| Admin | `ADMIN_LOGIN`, `ADMIN_LOGIN_FAILED`, `PORTS_CALIBRATED`, `CONFIG_CHANGED` |
| Relatório | `REPORT_GENERATED`, `EXPORT_COPIED` |

O catálogo é fonte única em `fieldimager/audit/events.py`; a §15.4 é gerada a partir dele no CI.

---

## 16. Integridade do software

### 16.1 Dois níveis

| Nível | O que cobre | Quem assina/sela | Quando muda |
|---|---|---|---|
| **Baseline da release** | Arquivos da release e configurações de sistema fornecidas pelo projeto | Chave privada Ed25519 de release, fora do aparelho | A cada release |
| **Selo do dispositivo** | `fieldimager.toml`, `device.json` | SHA-256 gravado pelo daemon em `seal.json` | Só por calibração/configuração no modo admin, sempre auditado |

### 16.2 Conteúdo do manifesto

```json
{
  "schema": 1,
  "product": "FieldImager",
  "version": "1.0.0",
  "git_commit": "…",
  "created_at": "2026-12-20T18:00:00Z",
  "hash_alg": "sha256",
  "files": [
    {"path": "/opt/fieldimager/fieldimager/daemon/main.py", "sha256": "…", "mode": "0644"},
    {"path": "/etc/udev/rules.d/10-fieldimager-ro.rules", "sha256": "…", "mode": "0644"},
    {"path": "/etc/systemd/system/fieldimagerd.service", "sha256": "…", "mode": "0644"},
    {"path": "/etc/modprobe.d/fieldimager.conf", "sha256": "…", "mode": "0644"},
    {"path": "/etc/fieldimager/release-pubkey.pem", "sha256": "…", "mode": "0644"},
    {"path": "/usr/bin/ewfacquirestream", "sha256": "…", "mode": "0755", "package": "ewf-tools"}
  ],
  "packages": {"ewf-tools": "…", "python3-pyside6.qtquick": "…", "cage": "…"}
}
```

- Cobertos: todo o código e QML da release, ferramentas, units systemd, regra udev, `modprobe.d`, chave pública, `ewfacquirestream`, `ewfverify`, `blockdev`, `blkid`.
- Bibliotecas do sistema **não** são hasheadas; suas versões ficam em `packages` e são **comparadas e registradas** (diferença = aviso, não bloqueio), para não quebrar a cada `apt upgrade` de segurança.
- Binários de pacote (`ewfacquirestream`, `blockdev`) têm hash que depende da versão do Debian; o manifesto de release é gerado num Pi de referência com as mesmas versões. Se o hash divergir por atualização do pacote, o estado é `UNTRUSTED` até nova release.

### 16.3 Processo de release (fora do aparelho)

```text
tag vX.Y.Z aprovada
  → CI/estação de release: staging igual ao /opt do aparelho
  → tools/make-manifest → release/manifest.json
  → tools/sign-manifest (chave privada em token/arquivo offline) → release/manifest.sig
  → commit "release: vX.Y.Z" + tag assinada
```

A chave privada **nunca** é commitada nem copiada para o aparelho (SR-009). `release/` contém apenas manifesto e assinatura.

### 16.4 Boot

```text
fieldimager-integrity.service (oneshot)
  1. verifica manifest.sig com release-pubkey.pem
  2. calcula SHA-256 e confere modo/dono de cada arquivo do manifesto
  3. confere seal.json contra fieldimager.toml e device.json
  4. grava /run/fieldimager/integrity.json: TRUSTED | DEV | UNTRUSTED + detalhes
fieldimagerd.service (Requires/After integrity)
  → lê o resultado, refaz 1–3 em memória, BOOT → PRECHECK ou UNTRUSTED
fieldimager-ui.service (After fieldimagerd)
```

### 16.5 Modo desenvolvimento

`install.sh --dev` instala o checkout atual sem assinatura. O integrity service gera um manifesto local e o estado fica `DEV`:

- faixa permanente "BUILD DE DESENVOLVIMENTO — não use em casos reais" na barra superior;
- aquisição permitida, mas relatório e log marcados `"build":"DEV"` em todas as páginas;
- alteração de arquivo após a instalação continua sendo detectada (contra o manifesto local).

---

## 17. Relatório e pacote da sessão

### 17.1 Estrutura no TARGET

```text
FI_20261202-134013_01JE5K/
├── <nome>.dd                     # ou <nome>.E01, .E02, …
├── audit_log.jsonl
├── audit_log.sha256
├── session_metadata.json
├── session_report.pdf
├── hashes.txt                    # formato sha256sum/md5sum
└── software_baseline/
    ├── manifest.json
    └── manifest.sig
```

### 17.2 Conteúdo do relatório

- **Identificação:** sessão, caso, evidência, operador, descrição, início/fim, data/hora confirmada pelo operador, versão e modo do software, versão do SO e kernel, modelo do aparelho, status da baseline e do selo.
- **SOURCE:** porta física, modelo, serial, capacidade (bytes e setores), tamanhos de setor, transporte, nós inicial/final, partições e filesystems detectados sem montar, estado RO ao longo da sessão, violações (sim/não).
- **TARGET:** porta física, modelo, serial, capacidade, espaço livre antes/depois, filesystem e label, validação, diretório.
- **Aquisição:** formato, compressão, segmentos, linha de comando E01, tamanho, duração, velocidade média, setores ilegíveis (quantidade e faixas), hashes da leitura.
- **Verificação:** método, hashes calculados, resultado.
- **Saúde:** temperatura máx., eventos de subtensão/throttling.
- **Auditoria:** número de eventos, hash final da cadeia, SHA-256 do arquivo de log, alertas, conclusão.
- **Rodapé:** aviso de uso (§4.4) e número da página.

`session_metadata.json` tem os mesmos dados em forma estruturada (schema versionado em `docs/schemas/session_metadata.v1.json`).

---

## 18. Requisitos de segurança operacional

| ID | Requisito |
|---|---|
| SR-001 | A SOURCE só é aberta com `O_RDONLY`; nunca `O_RDWR`/`O_WRONLY`/`SG_IO`. Verificado por teste estático (grep de flags) e de integração. |
| SR-002 | A aquisição é bloqueada se qualquer `ro != 1` (disco ou partição) na validação final. |
| SR-003 | Na dúvida entre SOURCE e TARGET, recusar. |
| SR-004 | A liberação RW é só do disco TARGET e da partição autorizada; nunca desativação global. |
| SR-004A | O label sozinho nunca autoriza escrita. |
| SR-004B | Sem formatação, particionamento ou rotulagem no aparelho. |
| SR-005 | Toda mudança RO/RW é registrada. |
| SR-006 | A mesma mídia não pode ser SOURCE e TARGET. |
| SR-007 | Sem operação se a assinatura do manifesto for inválida ou não verificável (exceto modo DEV explícito). |
| SR-008 | Sem aquisição se qualquer arquivo do manifesto divergir. |
| SR-009 | Chave privada de release fora do aparelho e do repositório. |
| SR-010 | Arquivos instalados pertencem a root e não são graváveis pelo usuário `fieldimager`. |
| SR-011 | Revalidação de integridade antes de operações críticas (FR-016). |
| SR-012 | A UI roda sem privilégios, sem `sudo`, sem acesso a `/dev/sd*` (usuário fora do grupo `disk`). |
| SR-013 | O daemon valida estado e argumentos de todo comando; caminhos são construídos pelo daemon. |
| SR-014 | Nenhum processo externo é chamado via shell; argumentos sempre em lista. |
| SR-015 | Sem serviços de rede expostos por padrão. SSH desabilitado após a instalação, exceto com `--keep-ssh`. |
| SR-016 | PIN admin com scrypt e bloqueio de 5 min após 5 erros. |

---

## 19. Requisitos não funcionais

| ID | Requisito | Medida |
|---|---|---|
| NFR-001 | Touch-first | Todo o fluxo sem teclado/mouse; alvos ≥ 56 px lógicos |
| NFR-002 | Legibilidade | Contraste de texto ≥ 7:1; texto de corpo ≥ 18 px lógicos; hashes ≥ 16 px mono |
| NFR-003 | Inicialização | Do boot à S1 em ≤ 45 s com NVMe, ≤ 75 s com SD (inclui integridade) |
| NFR-004 | Resiliência | Log preservado em erro, aborto, queda do daemon e queda de energia (eventos críticos com `fsync`) |
| NFR-005 | Determinismo | SOURCE/TARGET por topologia; falha segura sem correlação inequívoca |
| NFR-006 | Observabilidade | Toda transição e falha com timestamp, severidade e motivo |
| NFR-007 | Desempenho | Metas da §14.5 |
| NFR-008 | Responsividade | UI responde a toque em ≤ 100 ms durante a aquisição; o daemon processa comandos em ≤ 200 ms |
| NFR-009 | Resolução | Funciona sem cortes em 1280×800 (escala 1,0) e 1920×1200 (escala 1,5) |
| NFR-010 | Offline | Opera sem rede após a instalação |
| NFR-011 | Testabilidade | Cobertura de linhas ≥ 85% em `audit`, `integrity`, `protection`, `devices`; fluxo completo em simulação no CI |

---

## 20. Repositório, instalação e atualização

### 20.1 Estrutura do repositório

```text
FieldImager/
├── README.md
├── LICENSE                        # a definir (§24)
├── pyproject.toml                 # metadados, ruff, pytest (sem deps pip em runtime)
├── docs/
│   ├── SDD.md                     # este documento
│   ├── review/                    # revisões da spec
│   ├── history/                   # versões anteriores (Portable Imager 0.1.5)
│   ├── ui/mockups.html            # referência visual
│   ├── adr/                       # um arquivo por ADR
│   ├── schemas/                   # JSON Schemas (manifesto, metadados, evento)
│   └── traceability.md            # gerado: requisito → teste
├── src/fieldimager/
│   ├── core/  daemon/  devices/  protection/  imaging/
│   ├── audit/  report/  integrity/  health/  sim/  tools/
│   └── ui/
│       ├── app.py
│       ├── models/
│       ├── qml/  (Main.qml, screens/, components/, theme/Theme.qml)
│       └── i18n/ (fieldimager_pt_BR.ts, fieldimager_en.ts)
├── system/
│   ├── udev/10-fieldimager-ro.rules
│   ├── systemd/fieldimager-integrity.service
│   ├── systemd/fieldimagerd.service
│   ├── systemd/fieldimager-ui.service
│   ├── modprobe.d/fieldimager.conf
│   ├── packages.txt
│   ├── forbidden-packages.txt
│   └── fieldimager.toml.default
├── release/                       # manifest.json + manifest.sig das tags
├── keys/release-pubkey.pem        # só a chave PÚBLICA
├── scripts/
│   ├── install.sh
│   ├── update.sh                  # instalado como /usr/local/sbin/fieldimager-update
│   ├── uninstall.sh
│   └── dev-run.sh                 # roda daemon + UI em modo simulação no PC
├── sim/scenarios/*.toml
└── tests/
    ├── unit/
    ├── integration/               # loop, scsi_debug (Linux, root, CI)
    ├── sim/                       # fluxo completo em simulação
    └── hardware/                  # roteiros manuais no Pi (checklists)
```

### 20.2 Instalação no Pi (por git)

Pré-requisitos: Raspberry Pi OS 64-bit (trixie), com desktop (como o aparelho de referência) ou Lite, usuário admin criado, rede só durante a instalação.

```bash
sudo apt update && sudo apt install -y git
git clone https://github.com/devzeroo/FieldImager.git
cd FieldImager
git checkout v1.0.0            # sempre uma tag de release
sudo ./scripts/install.sh
sudo reboot
```

O que o `install.sh` faz (idempotente; aborta no primeiro erro com mensagem clara):

1. Confere hardware (`/proc/device-tree/model` contém "Raspberry Pi 5"), SO (trixie, arm64) e que está numa tag (ou `--dev`). Se detectar imagem com desktop (`lightdm` ou `labwc` instalados), converte para quiosque: desabilita `lightdm` e o autologin gráfico, define `multi-user.target` como padrão, desativa o automount do `pcmanfm` e trata `udisks2`/`gvfs` conforme §12.2. Os pacotes do desktop ficam instalados; `sudo fieldimager-admin desktop-mode on` volta temporariamente ao desktop para manutenção (registrado no log e indicado no pre-check).
2. Verifica `release/manifest.sig` da tag com `keys/release-pubkey.pem` (recusa sem assinatura, salvo `--dev`).
3. `apt install` de `system/packages.txt`; `apt purge` de `system/forbidden-packages.txt`.
4. Cria usuário `fieldimager` (sem senha, sem shell de login, fora de `disk`/`sudo`) e grupo `fieldimager`.
5. Copia a release para `/opt/fieldimager` (root, `0755`/`0644`), instala regras, units, `modprobe.d`, chave pública e configuração padrão.
6. Ajusta `config.txt` (`dtparam=rtc_bbat_vchg=3000000` se bateria recarregável; rotação/escala da tela) e `cmdline.txt` (`systemd.gpt_auto=0`, sem console no `tty1`).
7. Habilita `fieldimager-integrity`, `fieldimagerd`, `fieldimager-ui`; desabilita `getty@tty1`.
8. Executa o integrity service uma vez e mostra o resultado.
9. Pede o PIN de administrador (duas vezes) e grava em `device.json`.
10. Desabilita SSH ao final, a não ser que `--keep-ssh`.

No primeiro boot, sem `device.json` calibrado, o aparelho abre direto no assistente de calibração (após PIN).

### 20.3 Atualização

```bash
sudo fieldimager-update v1.0.1
```

`git fetch --tags` no clone de origem, checkout da tag, verificação da assinatura, reinstalação, verificação do integrity service, reboot. Calibração e PIN são preservados (o selo é refeito e o evento `CONFIG_CHANGED` registrado no próximo boot). Sem atualização automática.

### 20.4 Desenvolvimento no PC

```bash
sudo apt install python3-pyside6.qtquick qml6-module-qtquick-controls …   # ou equivalente da sua distro
./scripts/dev-run.sh --scenario sim/scenarios/happy_path.toml
```

`dev-run.sh` sobe daemon e UI em modo simulação, como usuário comum, com socket em `$XDG_RUNTIME_DIR`.

---

## 21. Estratégia de testes

### 21.1 Níveis

| Nível | Onde roda | Ferramentas | Cobre |
|---|---|---|---|
| Unitário | CI (GitHub Actions, x86 e arm64) | `pytest` | cadeia de hashes, canonicalização, manifesto, Ed25519, máquina de estados (tabela da §8.2 inteira), identidade, parsing de `mountinfo`/sysfs com fixtures, nomes de arquivo, validação de opções |
| Simulação | CI | `pytest` + backend `sim` + `pytest-qt` | fluxo completo, cenários de falha, protocolo do socket, UI headless (`QT_QPA_PLATFORM=offscreen`) |
| Integração Linux | CI com root (runner próprio ou VM) | `loop`, `scsi_debug`, `ewf-tools` | RO real no kernel, mounts, detecção de holder, RAW/E01 reais, verificação |
| Hardware | Pi 5 real, manual com roteiro | `tests/hardware/*.md` | portas físicas, calibração, energia, temperatura, touch, velocidade |

### 21.2 Casos obrigatórios (herdados e novos)

- Conectar SOURCE / TARGET; inverter portas; TARGET antes da SOURCE.
- Mesmo pendrive com `DestinoForenseRW` na SOURCE: continua RO e é SOURCE.
- TARGET sem label, label diferente (`destinoforenserw`, com espaço), duas partições com label, FAT32, NTFS, filesystem sujo, sem espaço.
- Desconectar SOURCE antes e durante a aquisição; desconectar TARGET durante.
- Montar a SOURCE manualmente durante a aquisição → `SESSION_COMPROMISED`.
- `blockdev --setrw` manual na SOURCE durante a aquisição → `SESSION_COMPROMISED`.
- Criar holder (loop/dm) sobre a SOURCE → falha.
- Setores ilegíveis (`scsi_debug` com `medium_error_start`) abaixo e acima do limite.
- Processo E01 morto com SIGKILL.
- Daemon morto durante a aquisição → sessão `INTERRUPTED`, arquivos `.INCOMPLETA`.
- Arquivo Python adulterado; regra udev alterada; `ewfacquirestream` diferente; manifesto alterado sem reassinar; assinatura trocada; chave pública trocada → `UNTRUSTED`.
- `device.json` alterado fora do admin → `SEAL_FAILURE`.
- Log: alterar linha, remover evento, reordenar, truncar final (detectado pela ancoragem).
- Reboot preserva a calibração; mudança da ordem de conexão não troca as funções; porta calibrada ausente → `TOPOLOGY_MISMATCH`.
- UX: fluxo inteiro só por toque em 1280×800 e 1920×1200; mensagens de erro compreendidas por um operador sem leitura prévia (teste com 3 pessoas).

### 21.3 Rastreabilidade

Todo teste declara `@pytest.mark.req("FR-006")`. O CI gera `docs/traceability.md` e falha se algum requisito "deve" da v1.0 não tiver teste.

---

## 22. Critérios de aceite da v1.0

A v1.0 está pronta quando, no Pi 5 de referência:

1. o aparelho liga direto na UI, sem desktop;
2. instalação a partir de `git clone` + `install.sh` numa imagem limpa funciona sem passos manuais além do PIN;
3. integridade e selo são verificados no boot e antes das operações críticas; qualquer adulteração bloqueia;
4. o pre-check reporta corretamente cada CHK;
5. SOURCE e TARGET são reconhecidos pela porta física, após reboot e em qualquer ordem;
6. a SOURCE permanece `ro=1` (disco e partições) durante todo o fluxo normal;
7. qualquer violação de proteção é detectada em ≤ 2 s durante a aquisição, registrada e mostrada em X1;
8. TARGET sem `DestinoForenseRW`, com filesystem não suportado ou sem espaço permanece RO com o motivo exibido;
9. imagens RAW e E01 de um SSD de 256 GB são criadas e verificadas (`VERIFIED`);
10. a velocidade atinge as metas da §14.5;
11. setores ilegíveis simulados são registrados e listados no relatório;
12. o pacote da sessão (§17.1) é gravado no TARGET e a cópia interna existe;
13. `fieldimager-verify-log` valida a cadeia, e detecta alteração/remoção/reordenação/truncamento;
14. o fluxo inteiro funciona só por toque nas duas resoluções da NFR-009;
15. o fluxo completo passa em simulação no CI, com a matriz de rastreabilidade sem lacunas.

---

## 23. Decisões arquiteturais (ADR)

Cada ADR terá arquivo próprio em `docs/adr/`. Resumo:

| ADR | Decisão | Status |
|---|---|---|
| ADR-001 | SOURCE/TARGET definidos por topologia física calibrada | Aceito |
| ADR-002 | Todo storage USB inicia RO via udev; só o TARGET validado recebe RW | Aceito |
| ADR-003 | Appliance em quiosque Wayland com `cage`, tela cheia | Aceito |
| ADR-004 | Log JSONL com cadeia SHA-256 e ancoragem do hash final | Aceito |
| ADR-005 | E01 por `ewfacquirestream` encapsulado em `ImageSink` | Aceito |
| ADR-006 | **Plataforma Raspberry Pi 5 + Raspberry Pi OS 64-bit (trixie)**, imagem com desktop atual convertida para quiosque, no lugar de Orange Pi + Ubuntu. Motivo: hardware disponível, suporte de longo prazo, duas USB 3 em controladores separados, RTC integrado, documentação e kernel mantidos pela fundação. | Proposto |
| ADR-007 | **Separação de privilégios**: daemon root + UI sem privilégio por socket Unix. Motivo: a UI (Qt, QML, teclado virtual) é a maior superfície de código e não deve tocar em dispositivos. | Proposto |
| ADR-008 | **Leitor próprio** alimentando RAW e E01. Motivo: progresso, hash e tratamento de setores iguais nos dois formatos, sem depender de `dd`/`ddrescue`. | Proposto |
| ADR-009 | **Qt Quick/QML** no lugar de Qt Widgets. Motivo: aceleração pela GPU, gestos e animações nativos para touch, separação visual/lógica. | Proposto |
| ADR-010 | **Baseline da release + selo do dispositivo** separados. Motivo: a calibração é local e não pode estar num manifesto assinado fora do aparelho. | Proposto |
| ADR-011 | **Dependências só do `apt`**, sem `pip` em runtime. Motivo: versões rastreáveis por `dpkg`, operação offline, baseline estável. | Proposto |
| ADR-012 | **Instalação por tag git assinada** com `install.sh` e modo `--dev` explícito. | Proposto |
| ADR-013 | **Sem pausa na v1.0**; só abortar. | Proposto |
| ADR-014 | **TARGET grava só em arquivo** sobre exFAT/ext4; sem escrita no dispositivo de bloco. | Proposto |

---

## 24. Questões em aberto

- [x] Tela: RTK CX101 10,1" 1920×1200 paisagem, HDMI, touch USB (medido em 28/11).
- [x] SO: manter o Raspberry Pi OS com desktop atual, convertido para quiosque com `cage` (decisão de 29/11).
- [x] Armazenamento do sistema: microSD 64 GB (NVMe opcional no futuro).
- [ ] Fonte: modelo não informado; `usb_max_current_enable=1` forçado (risco R-HW-1).
- [ ] Ventoinha/Active Cooler: será instalada depois (risco R-HW-2).
- [ ] Bateria do RTC: hoje ausente. Comprar? (modelo recarregável oficial)
- [ ] Executar a calibração no Pi real e registrar aqui os valores de `ID_PATH`/sysfs.
- [ ] Validar nomes exatos dos pacotes no trixie (`system/packages.txt`).
- [ ] Validar flags do `ewfacquirestream` da versão do trixie (§14.4).
- [ ] Licença do repositório.
- [ ] Onde fica a chave privada de release (arquivo offline, token, CI com segredo).
- [x] Idioma: inglês padrão, pt-BR opcional (decisão de 29/11).
- [ ] Política de retenção dos logs internos (padrão proposto: manter as últimas 200 sessões ou 2 GiB).
- [x] Ferramenta E01: `ewfacquirestream`.
- [x] Baseline: SHA-256 + Ed25519, chave privada fora, pre-check via systemd.
- [x] Nome do produto: FieldImager.
- [x] Plataforma: Raspberry Pi 5 16 GB.
- [x] Pausa: fora da v1.0 (ADR-013).
- [x] Comportamento após `SESSION_COMPROMISED`: §8.3 R-5.
- [x] Frequência de verificação: 2 s / 5 s (§7).
- [x] Ferramenta RAW: leitor próprio (ADR-008).
- [x] Relatório: PDF via Qt + JSON.

---

## 25. Plano de entrega da v1.0

| Marco | Conteúdo | Pronto quando |
|---|---|---|
| M0 — Fundação | Estrutura do repo, `pyproject`, CI, `core`, catálogo de eventos, Audit Engine, verificador de log | Testes da cadeia passam no CI |
| M1 — Simulação + UI | Backend `sim`, daemon com máquina de estados, protocolo do socket, UI QML com todas as telas sobre dados simulados | Fluxo completo navegável no PC com `dev-run.sh` |
| M2 — Dispositivos e proteção | `devices`, `protection`, regra udev, endurecimento, testes com `loop`/`scsi_debug` | Casos de proteção da §21.2 passam em integração |
| M3 — Aquisição | Leitor, hash, RawSink, E01Sink, verificação, setores ilegíveis, relatório | RAW e E01 verificados em integração |
| M4 — Integridade e instalação | Manifesto, assinatura, selo, integrity service, `install.sh`, `update.sh`, modo dev | Instalação limpa no Pi funciona; adulterações bloqueiam |
| M5 — Hardware | Calibração real, health monitor, testes manuais, ajustes de UI na tela real, medição de desempenho | Critérios da §22 cumpridos; tag `v1.0.0` assinada |

---

## 26. Histórico de revisões

| Versão | Data | Alteração |
|---|---|---|
| 1.0.0-draft.3 | 2026-11-29 | Decisões do Daniel: UI em inglês por padrão (pt-BR opcional); manter o Raspberry Pi OS com desktop atual, convertido para quiosque (`udisks2`/`gvfs` mascarados quando não removíveis); riscos de hardware registrados em §4.5 (fonte, cooler, RTC, desktop). |
| 1.0.0-draft.2 | 2026-11-29 | Inventário do Pi real (§5.1.1): tela RTK CX101 confirmada, touch numa USB 2, boot em microSD, kernel 6.18, desktop instalado (`install.sh --convert-desktop`), calibração com os dois caminhos sysfs de cada conector USB 3 (FR-001A), CHK-012 sinaliza `usb_max_current_enable` forçado, CHK-013 detecta o cooler. |
| 1.0.0-draft.1 | 2026-11-29 | Produto renomeado para **FieldImager**. Plataforma trocada para Raspberry Pi 5 + Raspberry Pi OS Lite (ADR-006). Revisão completa ([revisão](review/2026-11-29-revisao-sdd-v0.1.5.md)): modelo de ameaça; separação daemon/UI (ADR-007); mecanismo udev concreto e endurecimento (módulo `sg`, mdadm, LVM, udisks2); identidade de dispositivo; TARGET só em arquivo, exFAT/ext4, espaço, ejeção; pipeline de leitura própria (ADR-008); verificação definida; setores ilegíveis; canonicalização e ancoragem do log; catálogo de eventos; baseline + selo (ADR-010); pre-check com energia, temperatura e relógio; máquina de estados com tabela de transições; contrato das telas e redesenho visual; protocolo UI↔daemon; estrutura do repositório; instalação e atualização por git; modo simulação; plano de testes e marcos. |
| 0.1.5 | 2026-09-14 | (Portable Imager) Identidade física das portas USB via `ID_PATH`/sysfs, calibração, validação no boot, `USB_TOPOLOGY_MISMATCH`. |
| 0.1.4 | 2026-09-14 | Software Integrity Service: SHA-256, Ed25519, chave privada externa, pre-check via systemd. |
| 0.1.3 | 2026-09-14 | `ewfacquirestream` como engine E01. |
| 0.1.2 | 2026-09-14 | Autorização do TARGET por label `DestinoForenseRW`. |
| 0.1.1 | 2026-09-14 | Tela 10,1" 1920×1200 paisagem. |
| 0.1.0 | 2026-09-14 | Estrutura inicial. |
