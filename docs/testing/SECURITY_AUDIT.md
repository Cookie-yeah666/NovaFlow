# Security Audit

## Verified Controls

| Control | Evidence |
|---|---|
| Cloud denies Agent execution | API returns `403 desktop_required` |
| Cloud denies Science and raw uploads | Agent, Science, Library and material tests return 403 |
| Desktop token required | Missing/wrong token tests return 401 |
| Loopback Host required | Hostile Host returns 403 |
| Origin allowlist | Hostile Origin returns 403; Tauri Origin succeeds |
| CSRF marker | Mutating requests without marker return 403 |
| Token not returned | Runtime status omits token |
| Token not in URL or process args | Rust source and launch/smoke tests |
| Frozen installs | Embedded Runtime imports without system Python |
| Storage traversal | `..`, absolute paths and junction escape rejected |
| Storage owner isolation | Cross-owner read rejected |
| Cloud raw storage | StorageService rejects Cloud file writes |
| Sync validation | File fields, bytes and absolute paths rejected |
| Sync replay | Idempotency key returns the original result |
| Stale revisions | Older remote revision cannot overwrite local |
| API-key encryption | AES-256-GCM keyring; no plaintext stored |
| API-key rotation | Old and new key versions remain decryptable |
| Legacy DPAPI | Read compatibility retained on Windows |
| Runtime artifact hash | SHA256 mismatch rejected |
| Runtime signature | Ed25519 mismatch rejected |
| Unsafe ZIP | Absolute/traversal/symlink entries rejected |
| Atomic Runtime install | Failure restores previous version |
| Database migration | Checkpoint restore after failed SQL |
| User-data relocation | Hash verification and source retention |
| Uninstall default | Reference installer removes only `$INSTDIR` |

## Remaining Gaps

- Docker sandbox was not executed in this environment.
- Desktop local runtime is protected by application-level security, not OS-level sandboxing for every Python dependency.
- Cloud file rejection is enforced for known raw-file routes; future routes must be added to the policy and tested.
- Windows Authenticode signing is not configured.
- Clean-machine installation and uninstall are not tested.
- Public cloud deployment and external penetration testing are not performed.
