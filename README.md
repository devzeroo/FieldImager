# FieldImager

Appliance portátil e experimental de aquisição forense (não pericial) baseado em **Raspberry Pi 5**, com interface touch dedicada.

- Porta **SOURCE** sempre somente leitura; porta **TARGET** liberada para escrita só com porta física calibrada + label `DestinoForenseRW`.
- Imagens **RAW** e **E01**, **SHA-256** (MD5 opcional), verificação pós-aquisição.
- Log de auditoria JSONL encadeado por hash e relatório de sessão.
- Baseline de software assinada (Ed25519) verificada no boot.

> Este dispositivo não é um bloqueador de escrita de hardware certificado.

## Documentação

- [Especificação (SDD v1.0)](docs/SDD.md)
- [Revisão da spec v0.1.5](docs/review/2026-11-29-revisao-sdd-v0.1.5.md)
- [Telas de referência](docs/ui/mockups.html)
- [Spec original "Portable Imager" v0.1.5](docs/history/Portable_Imager_SDD_v0.1.5.md)

## Status

Especificação da v1.0 em revisão. Ainda não há código. A instalação no Pi será por `git clone` + `scripts/install.sh` (ver SDD §20).
