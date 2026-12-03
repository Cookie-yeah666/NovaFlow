# Release Checklist

- [ ] Full Python suite passes.
- [ ] Tauri Rust tests pass.
- [ ] Web Cloud browser acceptance passes.
- [ ] Desktop release build succeeds.
- [ ] Embedded Runtime imports required libraries.
- [ ] Raw release launches packaged `python.exe`.
- [ ] MSI and NSIS contain the Runtime.
- [ ] Manifest SHA256 values match artifacts.
- [ ] Manifest Ed25519 signatures verify with the official public key.
- [ ] Windows Authenticode certificate signs the executable and installer.
- [ ] Fresh clean Windows VM installs without Python/Node/Git/Docker.
- [ ] Desktop API rejects missing token and hostile origins.
- [ ] Cloud rejects execution and raw files.
- [ ] Upgrade preserves databases and user files.
- [ ] Uninstall preserves user data and Runtime policy.
- [ ] Database migration rollback is rehearsed.
- [ ] User-data relocation rollback is rehearsed.
- [ ] Release notes and minimum versions are published.
