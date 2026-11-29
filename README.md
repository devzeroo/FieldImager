# FieldImager

Experimental, portable digital media acquisition appliance (not for court-grade forensics) built on a **Raspberry Pi 5** with a dedicated touch interface.

- **SOURCE** port is always read-only; the **TARGET** port is enabled for writing only on the calibrated physical port and with the `DestinoForenseRW` label.
- **RAW** and **E01** images, **SHA-256** (MD5 optional), post-acquisition verification.
- Hash-chained JSONL audit log and session report.
- Signed software baseline (Ed25519) verified at boot.

> This device is not a certified hardware write blocker.

## Documentation

- [Software Design Document (SDD v1.0)](docs/SDD.md)
- [Review of spec v0.1.5](docs/review/2026-11-29-review-sdd-v0.1.5.md)
- [Reference screens](docs/ui/mockups.html)
- [Original "Portable Imager" spec v0.1.5](docs/history/Portable_Imager_SDD_v0.1.5.md) (archived as received, in Portuguese)

## Status

The v1.0 specification is under review. There is no code yet. Installation on the Pi will be through `git clone` + `scripts/install.sh` (see SDD §20).

## Language

Everything in this repository (code, comments, docs, commit messages) is written in English. The UI defaults to English, with an optional pt-BR translation.
