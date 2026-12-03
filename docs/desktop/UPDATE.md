# Desktop Update and Recovery

## Implemented

- Central release manifest without hardcoded installer URLs.
- Platform/architecture artifact selection.
- Download progress and retry in the Web download center.
- Browser-side SHA256 verification when CORS permits progress download.
- Runtime download resume, SHA256 and Ed25519 verification.
- Atomic Runtime replacement and previous-version rollback.
- SQLite migration checkpoint and failure restore.
- User-data relocation with integrity verification.

## Not Verified

- Windows Authenticode signing.
- Installation of a signed public release.
- Automatic in-app Desktop replacement after an update.
- Upgrade and uninstall on a clean Windows VM.

These require an official signing identity and a clean test environment. They must not be reported as production-verified until executed.
