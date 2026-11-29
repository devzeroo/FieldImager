# Portable Imager — Especificação de Software

> **Status:** Draft inicial  
> **Versão:** 0.1.5  
> **Abordagem:** Spec-Driven Development (SDD)  
> **Plataforma-alvo inicial:** Orange Pi + Ubuntu Linux + tela IPS touchscreen de 10,1" com resolução 1920×1200 em modo paisagem  
> **Escopo:** experimental, acadêmico, didático e de uso técnico não pericial

---

## 1. Propósito deste documento

Este documento é a especificação evolutiva do software **Portable Imager**. Ele será a principal fonte de verdade para o desenvolvimento e deverá orientar arquitetura, implementação, testes, interface, requisitos de segurança operacional, critérios de aceite e evolução do produto.

A intenção é utilizar uma abordagem **Spec-Driven Development**, de modo que novas funcionalidades sejam primeiro descritas, revisadas e aceitas nesta especificação antes de serem implementadas.

Este documento deve permanecer modular e fácil de revisar. Cada requisito deve, sempre que possível, possuir identificador próprio, critérios de aceite e rastreabilidade para testes.

---

## 2. Visão do produto

O Portable Imager será um appliance experimental de aquisição de mídias digitais baseado em Orange Pi e Ubuntu Linux, operado por uma interface gráfica touchscreen dedicada.

O equipamento terá duas portas físicas USB externamente identificadas:

- **SOURCE** — destinada à mídia de origem;
- **TARGET** — destinada à mídia de destino.

O sistema deverá tratar a porta SOURCE como uma interface protegida por controles de software, com política padrão de somente leitura, bloqueio de automount, verificação contínua de estado e geração de trilha de auditoria.

A porta TARGET poderá ser utilizada para escrita somente após identificação positiva da porta física e validações de segurança. Como barreira adicional, o dispositivo de destino deverá possuir um **label de autorização pré-configurado**, inicialmente definido como `DestinoForenseRW`. O appliance não deverá formatar nem preparar automaticamente a mídia de destino no MVP; essa preparação deverá ocorrer externamente.

O software não pretende substituir um write blocker de hardware nem alegar certificação forense. Seu propósito inicial é acadêmico, didático, experimental e técnico não pericial.

---

## 3. Princípios de projeto

### 3.1 Fail-closed

Sempre que houver dúvida, falha de identificação, erro de política ou condição inesperada, o sistema deverá preferir **não permitir escrita**.

### 3.2 Identidade por porta física

A distinção entre SOURCE e TARGET deverá ser baseada na **topologia física da USB**, e não apenas em nomes voláteis como `/dev/sda` e `/dev/sdb`.

O Device Manager deverá usar identificadores estáveis expostos pelo Linux, preferencialmente uma combinação de **`ID_PATH`**, caminho do dispositivo em **sysfs** e topologia USB, para associar cada conector físico à função SOURCE ou TARGET. Os nomes de bloco `/dev/sdX` serão tratados apenas como identificadores transitórios da sessão.

A associação física deverá ser persistida em uma configuração explícita do appliance. Durante o provisionamento inicial, o sistema deverá permitir uma etapa de **calibração das portas**, na qual o operador conecta uma mídia de teste em cada conector e o sistema registra o caminho físico correspondente.

A cada boot, o pre-check deverá validar se a topologia esperada ainda é compatível com a configuração registrada. Se houver divergência, ambiguidade ou impossibilidade de validar a porta física, o sistema deverá operar em modo **fail-closed**, manter os dispositivos em somente leitura e impedir a liberação do TARGET para RW até nova validação/reprovisionamento.

### 3.3 SOURCE somente leitura por padrão

Todo armazenamento USB deverá inicialmente ser tratado como somente leitura. Apenas um dispositivo validado na porta física TARGET poderá receber permissão explícita de escrita.

### 3.3.1 Autorização explícita do TARGET por label

A permissão de escrita no TARGET deverá exigir, além da porta física correta, um identificador lógico explícito do volume. Para o MVP, o label autorizado será exatamente:

```text
DestinoForenseRW
```

O label funciona como **segunda barreira de autorização**, nunca como único critério. Um dispositivo com esse label conectado à SOURCE continuará somente leitura. Um dispositivo sem esse label conectado à TARGET permanecerá bloqueado para escrita.

A mídia deverá ser formatada e rotulada previamente em outro computador. O appliance não deverá oferecer função de formatação no MVP.

### 3.4 Sem automount da origem

A mídia SOURCE não deverá ser automaticamente montada pelo sistema operacional.

### 3.5 Auditoria contínua

O sistema deverá registrar eventos relevantes desde o pré-check até o encerramento da sessão.

### 3.6 Integridade verificável

Logs e relatórios deverão possuir mecanismos de integridade, inicialmente por SHA-256 e, em fases posteriores, por encadeamento de hashes e/ou assinatura/HMAC.

### 3.7 Interface appliance-first

A aplicação deverá funcionar como interface principal do equipamento, preferencialmente em tela cheia, com interação otimizada para touchscreen de 10,1" (1920×1200) em modo paisagem.

### 3.8 Integridade do software por baseline assinada

O appliance deverá verificar a integridade dos arquivos críticos de software antes de liberar o uso operacional. A baseline válida será descrita por um manifesto contendo hashes SHA-256 dos arquivos protegidos e assinatura digital Ed25519 do manifesto.

A chave privada de assinatura deverá permanecer fora do appliance e ser utilizada apenas no processo de release. O appliance deverá conter somente a chave pública necessária à verificação da assinatura.

O MD5 não deverá ser utilizado como mecanismo primário de confiança da baseline. Poderá existir apenas como informação adicional de compatibilidade, sem função de autorização.

### 3.9 Defesa em profundidade da baseline

A verificação de integridade deverá ocorrer antes da aplicação principal e também antes de operações críticas. Os arquivos protegidos deverão ser de propriedade de `root` e não graváveis pelo usuário de execução da aplicação. Em caso de divergência de hash ou assinatura inválida, o sistema deverá adotar comportamento fail-closed e impedir a aquisição.

---

## 4. Escopo da primeira versão

A primeira versão funcional deverá contemplar:

1. inicialização do appliance;
2. pré-checagem do sistema;
3. identificação e validação da porta SOURCE;
4. aplicação e verificação da política de somente leitura;
5. identificação e validação da porta TARGET;
6. validação do label de autorização `DestinoForenseRW`;
7. liberação controlada de escrita no TARGET;
8. seleção de parâmetros de aquisição;
9. aquisição RAW e/ou E01;
10. cálculo de hash;
11. acompanhamento de progresso;
12. verificação final;
13. geração e exportação de log de auditoria;
14. geração de relatório de sessão;
15. verificação de integridade da baseline de software antes da operação;
16. validação de assinatura digital do manifesto de release;
17. bloqueio da aquisição quando a baseline estiver inválida ou não verificável.

Ficam inicialmente fora do escopo:

- certificação como write blocker;
- suporte nativo a SATA/NVMe sem adaptadores USB;
- aquisição física de dispositivos móveis;
- recuperação de dados danificados;
- análise forense de conteúdo;
- gestão de casos multiusuário;
- sincronização em nuvem.

---

## 5. Arquitetura lógica de alto nível

```text
┌─────────────────────────────────────────────────────────────┐
│                        Touch UI                             │
│               PySide6 / Qt (proposta inicial)              │
└───────────────────────────┬─────────────────────────────────┘
                            │
┌───────────────────────────▼─────────────────────────────────┐
│                  Application Controller                    │
│  sessão | estados | workflow | políticas | erros | UX      │
└───────┬───────────────┬───────────────┬───────────────┬─────┘
        │               │               │               │
        ▼               ▼               ▼               ▼
 Device Manager   Protection Engine   Imaging Engine   Audit Engine
 udev/sysfs       RO/RW policy        RAW/E01          logs/hash
 lsblk/findmnt    automount control    progress         reports
        │               │               │               │
        └───────────────┼───────────────┼───────────────┘
                        ▼               ▼
              Software Integrity Service
          SHA-256 manifest + Ed25519 verify
        │               │               │               │
        └───────────────┴───────────────┴───────────────┘
                            │
                       Ubuntu Linux
                            │
                    Orange Pi Hardware
```

---

## 6. Hardware de referência

### 6.1 Unidade de processamento

- Orange Pi, modelo a confirmar;
- Ubuntu Linux compatível com o hardware;
- armazenamento interno para sistema operacional e aplicação.

### 6.2 Interface de operação

- tela IPS touchscreen de 10,1" com resolução nativa 1920×1200;
- resolução de referência: **1920×1200**;
- orientação: **paisagem**;
- operação primária por toque.

### 6.3 Portas externas

Painel simplificado:

```text
┌───────────────────────────────────────────┐
│                                           │
│   SOURCE                           TARGET │
│ [ USB 3.x ]                     [ USB 3.x ]│
│   READ ONLY                     READ/WRITE │
│                                           │
└───────────────────────────────────────────┘
```

Os conectores externos poderão ser ligados às portas físicas do Orange Pi por extensores USB curtos montados no gabinete.

---

## 7. Máquina de estados da sessão

Estados iniciais propostos:

```text
BOOT
  ↓
PRECHECK
  ↓
WAIT_SOURCE
  ↓
VALIDATE_SOURCE
  ↓
WAIT_TARGET
  ↓
VALIDATE_TARGET
  ↓
ACQUISITION_OPTIONS
  ↓
READY_TO_ACQUIRE
  ↓
ACQUIRING
  ↓
VERIFYING
  ↓
COMPLETED
```

Estados excepcionais:

```text
WARNING
PROTECTION_FAULT
TARGET_ERROR
ACQUISITION_ERROR
SESSION_COMPROMISED
ABORTED
```

### 7.1 Regra de transição

Nenhuma etapa posterior deverá ser habilitada enquanto os critérios obrigatórios da etapa atual não tiverem sido satisfeitos.

---

## 8. Fluxo de interface

As telas já concebidas serão tratadas como referência visual inicial da experiência do usuário.

### 8.1 Tela 1 — System Pre-Check

Exibida antes da inserção de qualquer mídia.

Deverá verificar, no mínimo:

- Ubuntu e serviços necessários ativos;
- aplicação gráfica operacional;
- regras `udev` carregadas;
- automount desabilitado;
- política da porta SOURCE armada;
- política da porta TARGET pronta;
- ausência de mídia inesperada nas portas;
- acesso aos componentes de logging;
- relógio do sistema disponível;
- assinatura do manifesto de software válida;
- hashes SHA-256 dos arquivos críticos compatíveis com a baseline aprovada;
- integridade dos binários e arquivos de configuração críticos validada.

Resultado esperado:

```text
SYSTEM PRE-CHECK
✓ Ubuntu service ready
✓ Touch UI online
✓ Udev policy loaded
✓ USB automount disabled
✓ Source port read-only policy armed
✓ Target port policy ready
✓ Manifest signature valid
✓ Software baseline verified

Next action: connect the source device.
```

### 8.2 Tela 2 — Source Validation

Exibida após a inserção da mídia de origem.

Deverá mostrar:

- porta física reconhecida;
- fabricante/modelo;
- serial, se disponível;
- device node;
- capacidade;
- transporte;
- filesystem detectado, se identificável sem montagem;
- estado `RO` do kernel;
- confirmação de ausência de automount;
- confirmação de que o dispositivo não está montado RW.

Checagens obrigatórias:

```text
✓ Device detected on SOURCE port
✓ Kernel read-only flag: RO = 1
✓ Automount blocked
✓ Device not mounted
✓ Write protection policy active
```

Se qualquer verificação obrigatória falhar, o sistema deverá impedir o avanço.

### 8.3 Tela 3 — Destination Validation

Exibida após a inserção do TARGET.

Deverá revalidar a SOURCE e validar o TARGET.

SOURCE:

- continua na porta física autorizada;
- continua `RO=1`;
- continua não montada RW;
- identidade do dispositivo não mudou.

TARGET:

- detectado na porta física TARGET;
- é dispositivo diferente da SOURCE;
- capacidade conhecida;
- escrita permitida apenas após validação;
- label do volume exatamente igual a `DestinoForenseRW`;
- mídia previamente preparada fora do appliance;
- espaço disponível suficiente para a estratégia selecionada ou estimada.

Exemplo:

```text
SOURCE LOCK CHECK
✓ Source still on approved port
✓ Kernel read-only flag: RO = 1
✓ Source not mounted
✓ Write protection verified

DESTINATION CHECK
✓ Target detected on TARGET port
✓ Authorization label: DestinoForenseRW
✓ Read/write access allowed
✓ Source and target are different devices
✓ Sufficient space for acquisition
```

Após sucesso, habilitar **Continue to Acquisition Options**.

### 8.4 Tela 4 — Acquisition Options

Opções iniciais:

- formato: RAW / E01;
- nome do arquivo;
- diretório de destino;
- compressão, quando aplicável;
- SHA-256;
- MD5 opcional;
- identificação do caso;
- examinador/operador;
- notas;
- opção de segmentação, futuramente.

### 8.5 Tela 5 — Acquisition in Progress

Deverá exibir:

- SOURCE e TARGET;
- status de proteção;
- formato;
- percentual;
- bytes lidos;
- velocidade;
- tempo decorrido;
- ETA;
- cálculo de hash;
- eventos recentes do log;
- ações Pause / Abort, quando tecnicamente seguras.

### 8.6 Tela 6 — Acquisition Complete

Deverá exibir:

- resultado da aquisição;
- arquivo gerado;
- tamanho final;
- duração;
- hashes;
- resultado da verificação;
- estado final da SOURCE;
- estado da trilha de auditoria;
- botões para exportar relatório e log.

---

## 9. Requisitos funcionais

### FR-001 — Identificação física da porta SOURCE

O sistema deverá identificar a mídia conectada à porta física configurada como SOURCE independentemente do nome `/dev/sdX` atribuído pelo Linux. A identificação deverá usar os atributos de topologia disponíveis no Linux, preferencialmente `ID_PATH`, caminho sysfs e caminho USB físico, evitando qualquer dependência exclusiva de `/dev/sda`, `/dev/sdb` ou equivalentes.

**Critérios de aceite:**

- a mesma porta deverá continuar sendo reconhecida como SOURCE após reinicializações e alterações na ordem de enumeração dos dispositivos;
- a troca do nome de bloco de `/dev/sda` para `/dev/sdb` ou equivalente não poderá alterar a função lógica da porta;
- o sistema deverá conseguir registrar no log da sessão tanto a identidade física da porta quanto o nome de bloco transitório atribuído pelo kernel.

### FR-001A — Provisionamento e calibração das portas físicas

O appliance deverá possuir procedimento de provisionamento para associar explicitamente os conectores externos SOURCE e TARGET aos respectivos caminhos físicos USB identificados pelo Linux. A configuração resultante deverá ser persistida e incluída na baseline/configuração protegida do equipamento.

**Critérios de aceite:**

- o provisionamento deverá exigir confirmação separada da porta SOURCE e da porta TARGET;
- o sistema não deverá aceitar o mesmo caminho físico para as duas funções;
- após salvar a configuração, um reboot deverá preservar a associação;
- qualquer alteração da configuração deverá gerar evento de auditoria e exigir privilégio administrativo.

### FR-001B — Validação de topologia no boot

Durante o pre-check, o sistema deverá verificar se a topologia física observada é compatível com a configuração persistida.

**Critérios de aceite:**

- topologia compatível: o fluxo normal poderá prosseguir;
- topologia ausente, divergente ou ambígua: o sistema deverá sinalizar `USB_TOPOLOGY_MISMATCH`, manter os storages USB em RO e bloquear a autorização de TARGET RW;
- a interface deverá informar qual associação esperada não pôde ser validada;
- o evento deverá ser registrado no Audit Engine.

### FR-002 — Política padrão de somente leitura

Todo armazenamento USB conectado deverá iniciar em estado somente leitura até que seja explicitamente validado como TARGET.

### FR-003 — Bloqueio de automount

O sistema deverá impedir automount de dispositivos destinados à aquisição.

### FR-004 — Verificação de estado da SOURCE

O sistema deverá verificar o estado de proteção da SOURCE antes, durante e após a aquisição.

### FR-005 — Identificação do TARGET

O sistema deverá reconhecer o dispositivo conectado à porta física TARGET e confirmar que ele não é o mesmo dispositivo da SOURCE.

### FR-006 — Validação do TARGET por label de autorização

Antes de permitir escrita, o sistema deverá confirmar que o volume de destino possui exatamente o label configurado para autorização de escrita. No MVP, o valor obrigatório será `DestinoForenseRW`.

**Critério de aceite:** um dispositivo conectado à porta TARGET sem o label correto deve permanecer em somente leitura e a interface deverá informar explicitamente o motivo do bloqueio.

### FR-006A — Liberação controlada de escrita

Somente após validação positiva de **porta física TARGET + identidade distinta da SOURCE + label `DestinoForenseRW` + demais checagens de segurança** o sistema poderá permitir operações de escrita nesse dispositivo.

### FR-007 — Aquisição RAW

O sistema deverá permitir criação de imagem bit a bit em formato RAW.

### FR-008 — Aquisição E01

O sistema deverá permitir criação de imagem E01 utilizando, no MVP, o utilitário de linha de comando **`ewfacquirestream`**, pertencente ao ecossistema **libewf**.

A aplicação gráfica não deverá implementar diretamente o formato E01 nesta fase. O **Imaging Engine** será responsável por montar e executar o processo `ewfacquirestream`, capturar `stdout`/`stderr`, acompanhar o progresso, tratar códigos de saída e registrar no Audit Engine os eventos relevantes da aquisição.

A integração deverá ser encapsulada atrás de uma interface interna do Imaging Engine, de forma que uma futura substituição por integração direta com libewf/pyewf não exija alterações no restante da aplicação.

**Critérios de aceite:**

- o usuário poderá selecionar E01 na tela de opções de aquisição;
- o sistema deverá iniciar `ewfacquirestream` somente após todas as validações de SOURCE e TARGET;
- a origem deverá ser fornecida ao processo exclusivamente como dispositivo validado da SOURCE;
- a saída deverá ser gravada exclusivamente no TARGET validado;
- progresso, mensagens de erro e término do processo deverão ser refletidos na UI e registrados no log de auditoria;
- o código de saída do processo e a versão do `ewfacquirestream` deverão ser registrados na sessão.

### FR-009 — Hash

O sistema deverá calcular SHA-256 da aquisição. MD5 poderá ser oferecido como hash adicional de compatibilidade.

### FR-010 — Progresso

O sistema deverá apresentar progresso, bytes processados, velocidade, tempo decorrido e estimativa de conclusão.

### FR-011 — Relatório de sessão

O sistema deverá gerar relatório contendo informações de hardware, mídia, parâmetros de aquisição, hashes, resultados e eventos relevantes.

### FR-012 — Exportação de auditoria

O sistema deverá permitir exportar o log de auditoria juntamente com seu hash de integridade.

### FR-013 — Verificação de integridade da baseline de software

Antes de liberar o fluxo operacional, o sistema deverá verificar a integridade de todos os arquivos definidos como críticos na baseline da release.

A verificação deverá utilizar SHA-256 e comparar os valores calculados com um `manifest.json` pertencente à release aprovada.

O manifesto deverá incluir, no mínimo:

- versão da release;
- lista de arquivos protegidos;
- caminho relativo ou absoluto esperado;
- hash SHA-256 esperado;
- identificação do algoritmo de hash;
- metadados mínimos de geração da baseline.

### FR-014 — Validação da assinatura do manifesto

O `manifest.json` deverá possuir assinatura digital Ed25519. O appliance deverá validar a assinatura utilizando somente a chave pública correspondente à release autorizada.

**Critério de aceite:** qualquer alteração no manifesto ou uso de assinatura inválida deverá colocar o sistema em estado `UNTRUSTED` e impedir aquisição.

### FR-015 — Pre-check de integridade independente da aplicação principal

A primeira verificação da baseline deverá ocorrer fora do processo principal da interface, preferencialmente por serviço dedicado ou etapa `ExecStartPre` do `systemd`.

A aplicação principal somente deverá iniciar em modo operacional após resultado positivo dessa verificação.

### FR-016 — Revalidação antes de operações críticas

A aplicação deverá solicitar nova validação de integridade, pelo menos, antes de:

- liberar o TARGET para RW;
- iniciar aquisição RAW ou E01;
- exportar relatório/manifesto final da sessão.

### FR-017 — Registro da baseline na sessão

Cada sessão deverá registrar:

- versão do software;
- status da assinatura do manifesto;
- identificador/hash da baseline;
- quantidade de arquivos verificados;
- resultado da verificação;
- divergências encontradas, se houver.

### FR-018 — Verificação de binários e configurações críticas

O manifesto poderá incluir, além dos arquivos Python da aplicação, dependências externas e arquivos de configuração críticos, incluindo inicialmente candidatos como:

- `/usr/bin/ewfacquirestream`;
- utilitários de sistema usados pelo software, quando sua integridade for relevante à política de segurança;
- regras `udev` do appliance;
- unidade `systemd` do Portable Imager;
- arquivos de configuração que definam as portas SOURCE/TARGET e políticas de proteção.

A lista definitiva deverá ser determinada na fase de implementação e documentada na baseline de release.

---

## 10. Proteção da SOURCE

### 10.1 Política

A SOURCE deverá permanecer somente leitura durante toda a sessão.

O sistema deverá verificar pelo menos:

- topologia USB;
- device node atual;
- `/sys/block/<device>/ro`;
- informações de montagem;
- opções de montagem, caso exista montagem;
- identidade do dispositivo;
- eventos de desconexão/reconexão.

### 10.2 Condição proibida

Qualquer ocorrência de montagem RW da SOURCE deverá ser considerada evento crítico de auditoria.

### 10.3 Resposta a violação

Ao detectar potencial violação de proteção, o sistema deverá:

1. registrar imediatamente o evento;
2. alterar o estado da sessão para `PROTECTION_FAULT` ou `SESSION_COMPROMISED`;
3. apresentar alerta destacado na interface;
4. impedir novas operações de escrita relacionadas à sessão;
5. preservar o log já produzido;
6. exigir confirmação explícita para encerramento/continuidade, conforme política a definir.

---

## 11. Auditoria e logging

### 11.1 Objetivo

Permitir reconstrução cronológica da sessão e identificação posterior de qualquer momento em que a SOURCE tenha perdido a condição esperada de somente leitura.

### 11.2 Eventos mínimos

O log deverá registrar:

- início da aplicação;
- início da sessão;
- resultado do pre-check;
- conexão/desconexão de mídias;
- porta física;
- identificação dos dispositivos;
- mudanças de device node;
- aplicação de RO;
- verificação de RO;
- eventos de mount/unmount;
- tentativa ou ocorrência de RW na SOURCE;
- leitura do label do TARGET;
- rejeição de TARGET sem label autorizado;
- liberação RW do TARGET;
- início da aquisição;
- checkpoints periódicos;
- pausa/retomada;
- abortamento;
- erros de leitura/escrita;
- finalização;
- hashes;
- exportação de relatório/log.

### 11.3 Estrutura inicial do evento

Formato sugerido: JSON Lines (`.jsonl`).

```json
{
  "sequence": 42,
  "timestamp": "2026-09-14T13:40:13-03:00",
  "session_id": "...",
  "event": "SOURCE_STATE_CHECK",
  "severity": "INFO",
  "port": "SOURCE",
  "device": "/dev/sda",
  "physical_path": "...",
  "ro": true,
  "mounted": false,
  "mount_mode": null,
  "previous_hash": "...",
  "event_hash": "..."
}
```

### 11.4 Encadeamento de integridade

Cada evento deverá poder incluir o hash do evento anterior.

Modelo:

```text
H1 = SHA256(evento_1)
H2 = SHA256(evento_2 + H1)
H3 = SHA256(evento_3 + H2)
...
```

O objetivo é permitir detectar alteração, remoção ou reordenação de eventos.

### 11.5 Fechamento do log

Ao fim da sessão:

- calcular SHA-256 do log final;
- registrar o hash no relatório;
- gerar manifesto de integridade;
- opcionalmente, em versão futura, assinar digitalmente ou usar HMAC.

---

## 12. Monitoramento contínuo

A proteção da SOURCE não deverá ser verificada apenas na inserção.

O software deverá executar verificações:

- por eventos `udev`;
- por eventos de montagem;
- periodicamente durante a sessão;
- imediatamente antes do início da aquisição;
- durante a aquisição;
- imediatamente após a aquisição.

Estado mínimo exibido na UI:

```text
SOURCE PROTECTION
RO flag: ACTIVE
Mounted: NO
RW violation detected: NO
Last verification: HH:MM:SS
Audit chain: VALID
```

---

## 13. Requisitos de segurança operacional

### SR-001
A SOURCE não deverá ser deliberadamente aberta pela aplicação com permissão de escrita.

### SR-002
A aquisição deverá ser bloqueada se `RO != 1` na SOURCE no momento da validação final.

### SR-003
A aplicação deverá preferir recusar operação quando não conseguir distinguir com segurança SOURCE e TARGET.

### SR-004
A liberação de RW deverá ser específica ao TARGET validado e não uma desativação global da política RO.

### SR-004A
A presença do label `DestinoForenseRW` não deverá, isoladamente, autorizar escrita. O sistema deverá exigir simultaneamente que o dispositivo esteja conectado à porta física TARGET configurada e cumpra todas as demais validações.

### SR-004B
O appliance não deverá oferecer função de formatação, particionamento destrutivo ou aplicação automática do label `DestinoForenseRW` no MVP. A preparação da mídia deverá ocorrer externamente.

### SR-005
A aplicação deverá registrar qualquer mudança de estado relacionada a RO/RW.

### SR-006
A aplicação deverá impedir que a mesma mídia seja simultaneamente tratada como SOURCE e TARGET.

### SR-007
A aplicação não deverá entrar em modo operacional se a assinatura Ed25519 do manifesto da baseline for inválida ou não puder ser verificada.

### SR-008
A aplicação não deverá iniciar aquisição se qualquer arquivo crítico definido no manifesto apresentar hash SHA-256 divergente da baseline aprovada.

### SR-009
A chave privada utilizada para assinatura das releases não deverá residir no appliance.

### SR-010
Os arquivos do Portable Imager deverão ser protegidos contra alteração pelo usuário normal de execução da aplicação.

### SR-011
A integridade da baseline deverá ser revalidada antes de operações críticas definidas nesta especificação.

---


## 13A. Integridade do software e baseline de release

### 13A.1 Estrutura proposta

Estrutura conceitual inicial:

```text
/opt/portable-imager/
├── main.py
├── ui/
├── services/
├── acquisition/
├── config/
└── integrity/
    ├── manifest.json
    ├── manifest.sig
    └── public_key.pem
```

A localização definitiva da chave pública poderá ser separada do diretório da aplicação e protegida por permissões do sistema.

### 13A.2 Processo de release

A geração da baseline deverá ocorrer fora do appliance:

```text
Código aprovado
   ↓
Gerar SHA-256 dos arquivos protegidos
   ↓
Gerar manifest.json
   ↓
Assinar manifest.json com chave privada Ed25519
   ↓
Distribuir software + manifesto + assinatura
```

A chave privada de release não deverá ser copiada para o appliance.

### 13A.3 Processo de boot

```text
Boot
 ↓
Software Integrity Service
 ↓
Validar assinatura Ed25519 do manifesto
 ↓
Calcular SHA-256 dos arquivos protegidos
 ↓
Comparar com baseline
 ↓
Tudo válido?
 ├─ SIM → liberar Portable Imager
 └─ NÃO → estado UNTRUSTED / aquisição bloqueada
```

### 13A.4 Proteção de arquivos

Os arquivos da aplicação e da baseline deverão ser:

- de propriedade de `root`;
- não graváveis pelo usuário de execução da aplicação;
- alteráveis somente por fluxo de atualização autorizado;
- revalidados após atualização.

### 13A.5 Estado exibido na UI

A tela de pre-check deverá apresentar, de forma resumida:

```text
SOFTWARE INTEGRITY
✓ Manifest signature valid
✓ Release version: 0.1.4
✓ Protected files verified
✓ Configuration baseline valid
✓ Acquisition engine verified

Software state: TRUSTED
```

Em caso de falha:

```text
SOFTWARE INTEGRITY FAILURE
✗ Baseline mismatch detected
System state: UNTRUSTED
Acquisition disabled
```

A UI poderá mostrar o arquivo divergente e os hashes esperado/encontrado em uma tela de detalhes de diagnóstico.


## 14. Requisitos não funcionais

### NFR-001 — Touch-first

Todos os controles principais deverão ser utilizáveis confortavelmente em tela de 10,1" e resolução nativa 1920×1200.

### NFR-002 — Legibilidade

A interface deverá priorizar alto contraste, botões grandes e estados visuais claros.

### NFR-003 — Inicialização

O sistema deverá poder iniciar diretamente na aplicação, sem exigir interação com o desktop Ubuntu.

### NFR-004 — Resiliência

A aplicação deverá preservar o log mesmo em caso de erro de aquisição ou abortamento.

### NFR-005 — Determinismo

A associação SOURCE/TARGET deverá ser persistente e baseada em configuração explícita da topologia física. A implementação deverá tolerar mudanças nos nomes `/dev/sdX` entre boots e deverá falhar de forma segura se `ID_PATH`, sysfs ou a topologia esperada não puderem ser correlacionados de forma inequívoca.

### NFR-006 — Observabilidade

Falhas e transições de estado relevantes deverão ser registradas com timestamp e severidade.

---

## 15. Relatório de sessão

Conteúdo proposto:

### Identificação

- Session ID;
- Case ID;
- operador;
- data/hora de início e fim;
- versão do software;
- versão do sistema operacional;
- status da assinatura do manifesto;
- identificador/hash da baseline;
- resultado da checagem de integridade do software.

### SOURCE

- porta física;
- modelo;
- serial;
- capacidade;
- transporte;
- device node inicial/final;
- estado RO;
- eventos de montagem;
- existência de violação RW.

### TARGET

- porta física;
- modelo;
- serial;
- capacidade;
- espaço disponível;
- filesystem e label detectados;
- resultado da validação do label de autorização;
- destino do arquivo.

### Aquisição

- formato;
- compressão;
- tamanho;
- duração;
- velocidade média;
- erros de leitura;
- hash(es).

### Auditoria

- número de eventos;
- hash final do log;
- estado da cadeia;
- alertas;
- conclusão da sessão;
- baseline de software utilizada;
- resultado final da verificação de integridade.

---

## 16. Pacote de exportação

Estrutura inicial sugerida:

```text
session_<id>/
├── acquisition.E01            # ou .raw
├── audit_log.jsonl
├── audit_log.sha256
├── session_metadata.json
├── session_report.pdf
├── hashes.txt
├── manifest.sha256
├── software_baseline.json
└── software_baseline.sig
```

A presença da própria imagem no pacote poderá ser opcional, dependendo do tamanho e do fluxo de exportação.

---

## 17. Tecnologias candidatas

Ainda não constituem decisão final.

### Interface

- Python 3;
- PySide6 / Qt.

### Detecção de dispositivos

- `udev` / `pyudev`;
- `lsblk`;
- `/sys`;
- `udevadm`.

### Montagem e estado

- `findmnt`;
- `/proc/self/mountinfo`;
- `udisks2` apenas se estritamente necessário;
- política de automount desabilitada.

### Proteção

- `blockdev --setro`;
- sysfs/block layer;
- regras `udev`.

### Aquisição

Decisão para o MVP:

- RAW: mecanismo ainda a confirmar, com candidatos `dd`, `ddrescue` ou leitura controlada pelo Imaging Engine;
- E01: **`ewfacquirestream`** como ferramenta padrão do MVP;
- a UI deverá executar a ferramenta por meio do Imaging Engine, sem acoplamento direto da camada visual ao comando externo;
- `stdout`, `stderr`, código de saída, versão da ferramenta e parâmetros efetivos deverão ser registrados para auditoria.

### Hash

- SHA-256 via biblioteca padrão ou ferramenta externa validada.

### Integridade do software

- SHA-256 para hashes da baseline;
- `manifest.json` como catálogo dos artefatos protegidos;
- Ed25519 para assinatura digital da baseline;
- serviço dedicado de pre-check e/ou `ExecStartPre` no `systemd`;
- chave privada mantida fora do appliance;
- chave pública disponível no appliance somente para verificação.

---

## 18. Estratégia de testes

### 18.1 Testes unitários

- identificação da porta;
- transição de estados;
- validação RO/RW;
- geração de eventos;
- encadeamento de hash;
- geração e validação de manifesto SHA-256;
- validação de assinatura Ed25519;
- transição para estado `UNTRUSTED`.

### 18.2 Testes de integração

- conectar SOURCE;
- conectar TARGET;
- inverter portas;
- desconectar durante aquisição;
- reconectar;
- tentar montar SOURCE;
- simular perda de RO;
- TARGET sem espaço;
- dispositivo duplicado;
- TARGET sem label;
- TARGET com label incorreto;
- dispositivo com `DestinoForenseRW` conectado por engano à SOURCE;
- falha de leitura;
- arquivo Python crítico adulterado;
- `ewfacquirestream` divergente da baseline;
- regra `udev` alterada;
- manifesto alterado;
- assinatura do manifesto inválida;
- revalidação da baseline antes da aquisição.

### 18.3 Testes de auditoria

- alterar uma linha do log e verificar detecção;
- remover evento;
- reordenar eventos;
- truncar log;
- comparar manifesto final;
- alterar arquivo protegido e confirmar bloqueio;
- alterar o manifesto sem reassinar e confirmar bloqueio;
- substituir a assinatura e confirmar bloqueio;
- confirmar que uma baseline íntegra libera o fluxo.
- reiniciar o appliance e confirmar persistência do mapeamento físico SOURCE/TARGET;
- alterar a ordem de conexão dos discos e confirmar que `/dev/sdX` não redefine SOURCE/TARGET;
- simular divergência de `ID_PATH`/sysfs/topologia e confirmar `USB_TOPOLOGY_MISMATCH` com bloqueio de TARGET RW.

### 18.4 Testes de UX

- uso completo por touchscreen;
- legibilidade em 1920×1200;
- operação sem teclado/mouse;
- alertas compreensíveis.

---

## 19. Critérios de aceite do MVP

O MVP será considerado funcional quando:

1. o sistema iniciar diretamente na aplicação;
2. o pre-check identificar corretamente o estado do appliance;
3. SOURCE e TARGET forem reconhecidos pela porta física;
4. a SOURCE permanecer `RO=1` durante o fluxo normal;
5. o sistema impedir avanço quando a SOURCE não estiver protegida;
6. um TARGET sem `DestinoForenseRW` permanecer bloqueado para escrita;
7. o TARGET for liberado para escrita somente após validação da porta física e do label autorizado;
8. uma imagem RAW puder ser criada com sucesso;
9. SHA-256 puder ser calculado e verificado;
10. o progresso puder ser acompanhado pela tela;
11. a sessão gerar log auditável e exportável;
12. uma tentativa/ocorrência RW da SOURCE for registrada e destacada;
13. a interface funcionar integralmente em touchscreen 10,1" 1920×1200 em modo paisagem;
14. a assinatura Ed25519 do manifesto ser validada no pre-check;
15. todos os arquivos críticos da baseline apresentarem SHA-256 válido;
16. qualquer alteração em arquivo protegido impedir o início da aquisição;
17. a sessão registrar a versão e o identificador da baseline utilizada.

---

## 20. Limitações conhecidas

- a proteção é implementada por software;
- não existe isolamento elétrico/lógico equivalente a um write blocker dedicado;
- componentes do kernel ou drivers com privilégios suficientes podem, em tese, contornar controles de espaço de usuário;
- adaptadores USB-SATA/NVMe podem possuir comportamentos próprios;
- labels de filesystem podem ser alterados ou imitados e, por isso, são tratados apenas como uma barreira adicional, não como identidade criptográfica do dispositivo;
- o projeto inicial não possui certificação forense;
- logs íntegros demonstram eventos observados pelo sistema, não constituem prova absoluta de impossibilidade de escrita em hardware.

---

## 21. Aviso de uso

Texto inicial proposto para o produto:

> **Experimental software-based acquisition appliance. Source protection is implemented by operating-system controls and continuous auditing. This device is not a certified hardware write blocker.**

Versão em português:

> **Appliance experimental de aquisição baseado em controles de software. A proteção da mídia de origem é implementada pelo sistema operacional e por monitoramento contínuo. Este dispositivo não é um bloqueador de escrita de hardware certificado.**

---

## 22. Decisões arquiteturais (ADR)

### ADR-001 — SOURCE e TARGET definidos por topologia física

**Status:** Aceito  
**Decisão:** usar a topologia física USB como identidade primária da função da porta, preferencialmente correlacionando `ID_PATH`, caminho sysfs e caminho USB físico. A configuração será criada por provisionamento/calibração e validada a cada boot. Nomes `/dev/sdX` serão considerados transitórios.  
**Motivação:** nomes `/dev/sdX` são voláteis e podem mudar entre boots ou conforme a ordem de conexão. O uso da topologia física reduz risco de inversão lógica entre SOURCE e TARGET. Em caso de divergência da topologia esperada, o sistema deve falhar de forma segura e não autorizar escrita no TARGET.

### ADR-002 — Todos os storages USB iniciam RO

**Status:** Proposto  
**Decisão:** aplicar política default-read-only; somente TARGET validado recebe RW.  
**Motivação:** comportamento fail-closed.

### ADR-003 — Interface em modo appliance

**Status:** Proposto  
**Decisão:** aplicação gráfica dedicada, tela cheia, touchscreen 10,1" 1920×1200 em modo paisagem.  
**Motivação:** reduzir complexidade operacional e aproximar o comportamento de um equipamento dedicado.

### ADR-004 — Log com cadeia de hashes

**Status:** Proposto  
**Decisão:** usar eventos estruturados com hash do evento anterior.  
**Motivação:** permitir auditoria de alteração/reordenação/remoção de eventos.

### ADR-005 — E01 via `ewfacquirestream` no MVP

**Status:** Aceito  
**Decisão:** utilizar o utilitário `ewfacquirestream` como engine de criação de imagens E01 na primeira versão.  
**Motivação:** reduzir complexidade do MVP, reutilizar uma ferramenta consolidada do ecossistema libewf e manter a lógica de aquisição separada da interface gráfica. A integração deverá ocorrer por uma camada adaptadora do Imaging Engine para permitir substituição futura sem impacto na UI ou no workflow.

---

## 23. Questões em aberto

Itens a decidir nas próximas revisões:

- [ ] modelo exato do Orange Pi;
- [ ] versão/distribuição Ubuntu;
- [ ] executar a calibração definitiva das portas SOURCE/TARGET no Orange Pi físico e registrar os valores reais de `ID_PATH`/sysfs/topologia USB;
- [ ] PySide6 confirmado como framework de UI;
- [x] ferramenta para E01 no MVP: `ewfacquirestream`;
- [ ] política de pausa durante aquisição;
- [ ] comportamento exato após `SESSION_COMPROMISED`;
- [ ] frequência de verificação periódica da SOURCE;
- [ ] uso de HMAC ou assinatura digital para logs;
- [x] baseline de software: SHA-256 + manifesto assinado com Ed25519;
- [x] chave privada da release mantida fora do appliance;
- [x] pre-check independente da aplicação principal via serviço/systemd;
- [ ] lista definitiva de binários e arquivos de configuração incluídos na baseline;
- [ ] política de rotação/persistência de logs;
- [ ] formato do relatório PDF;
- [ ] nomenclatura definitiva do software;
- [ ] armazenamento interno de configurações;
- [ ] mecanismo de atualização do appliance.

---

## 24. Backlog inicial derivado da especificação

### Épico A — Appliance base

- boot do Ubuntu;
- autostart da aplicação;
- tela cheia;
- suporte touchscreen.

### Épico B — Device Manager

- detectar USB;
- mapear topologia física;
- coletar `ID_PATH`, caminho sysfs e caminho USB;
- implementar assistente de calibração SOURCE/TARGET;
- persistir configuração física das portas;
- validar topologia no boot;
- detectar e sinalizar `USB_TOPOLOGY_MISMATCH`;
- identificar SOURCE/TARGET independentemente de `/dev/sdX`;
- coletar metadados.

### Épico C — Protection Engine

- default RO;
- automount off;
- validação RO;
- liberação controlada TARGET;
- monitoramento contínuo.

### Épico D — Workflow UI

- Pre-Check;
- Source Validation;
- Destination Validation;
- Acquisition Options;
- Progress;
- Complete;
- Error/Compromised.

### Épico E — Imaging Engine

- RAW;
- E01 via `ewfacquirestream`;
- camada adaptadora para execução de ferramentas externas;
- captura e interpretação de `stdout`/`stderr`;
- progresso;
- tratamento de erro e códigos de saída;
- cancelamento controlado;
- registro da versão e dos parâmetros efetivos da ferramenta de aquisição.

### Épico F — Audit Engine

- JSONL;
- timestamps;
- sequência;
- cadeia de hashes;
- hash final;
- exportação.

### Épico G — Reporting

- relatório de sessão;
- manifesto;
- pacote de exportação.

### Épico H — Software Integrity

- gerador de `manifest.json`;
- cálculo SHA-256 dos artefatos protegidos;
- assinatura Ed25519 no pipeline de release;
- validação da assinatura no appliance;
- serviço de integridade pré-start;
- revalidação antes de operações críticas;
- estado `TRUSTED` / `UNTRUSTED`;
- registro da baseline no Audit Engine;
- diagnóstico de divergências;
- proteção de arquivos por permissões de sistema.

---

## 25. Histórico de revisões

| Versão | Data | Alteração |
|---|---|---|
| 0.1.5 | 2026-09-14 | Formalização da identidade física das portas USB: uso de `ID_PATH`/sysfs/topologia, calibração e persistência SOURCE/TARGET, validação a cada boot, independência de `/dev/sdX` e fail-closed em caso de `USB_TOPOLOGY_MISMATCH`. |
| 0.1.4 | 2026-09-14 | Adição do Software Integrity Service: baseline de release com SHA-256, manifesto assinado com Ed25519, chave privada externa ao appliance, pre-check independente via systemd/serviço dedicado, proteção de arquivos por root, revalidação antes de operações críticas e novos requisitos/ADRs/testes. |
| 0.1.3 | 2026-09-14 | Definição do `ewfacquirestream` como engine E01 do MVP; requisitos, arquitetura, backlog e ADR atualizados para refletir integração por processo externo encapsulada no Imaging Engine. |
| 0.1.2 | 2026-09-14 | Adição da autorização do TARGET por label `DestinoForenseRW`, mantendo política fail-closed e preparação externa da mídia de destino. |
| 0.1.1 | 2026-09-14 | Atualização da plataforma visual: tela IPS touchscreen de 10,1" com resolução 1920×1200 em modo paisagem. Requisitos de UI e critérios de aceite ajustados. |
| 0.1.0 | 2026-09-14 | Estrutura inicial da especificação, consolidando arquitetura, fluxo de telas, proteção SOURCE/TARGET e auditoria. |

---

## 26. Próxima revisão sugerida

A próxima iteração deverá detalhar principalmente:

1. **contrato funcional de cada tela**;
2. **modelo formal de eventos de auditoria**;
3. **regras exatas de transição da máquina de estados**;
4. **estratégia Linux/udev para SOURCE/TARGET**;
5. **API interna entre UI, Device Manager, Protection Engine, Imaging Engine e Audit Engine**;
6. **critérios de teste para cada requisito FR/SR/NFR**.

