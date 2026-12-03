# Runtime and Release Manager

## Manifest

Each release contains:

- Product kind: `desktop` or `runtime`.
- Version and channel.
- Platform and architecture.
- Download URL and size.
- SHA256.
- Base64 Ed25519 signature over the 32-byte SHA256 digest.

See `release/manifest.example.json`.

## Download

- Partial files are stored as `.part`.
- Resumable requests use HTTP Range.
- Size and SHA256 are verified before promotion.
- Failed files do not replace the final artifact.

## Installation

- Signature and archive paths are validated first.
- ZIP absolute paths, traversal and symlink entries are rejected.
- Extraction occurs in staging.
- The package must contain `manifest.json`.
- Existing Runtime is renamed to a backup.
- New Runtime becomes `current`.
- Failure restores the prior directory.
- The latest successful prior version is retained for rollback.

## Signing

Run `scripts/release/build_manifest.py` with an Ed25519 private key, or call `scripts/desktop/build_windows.ps1` with `-SigningKey` and `-RuntimeArchive`.

No production private key or official Windows Authenticode certificate was used in this session; public release signing remains BLOCKED.
