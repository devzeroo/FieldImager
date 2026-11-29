# Release keys

`release-pubkey.pem` (when present) is the **public** Ed25519 key that verifies
`release/manifest.sig` (SDD 16.3, FR-014). It is installed as
`/etc/fieldimager/release-pubkey.pem`.

The private key is **never** committed and never copied to the device (SR-009).
Create the pair on an offline workstation:

```bash
PYTHONPATH=src python3 -m fieldimager.tools.release keygen --out ~/fieldimager-keys
cp ~/fieldimager-keys/release-pubkey.pem keys/
```

Until a public key is committed, only DEV installations (`install.sh --dev`) are possible.

The whole release procedure is in [docs/RELEASING.md](../docs/RELEASING.md).
