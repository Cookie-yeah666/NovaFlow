# StudyForge Acceptance Report

| # | Requirement | Result | Evidence / blocker |
|---|---|---|---|
| 1 | Web exposes all major feature entries | PASS | Playwright full-navigation test |
| 2 | Web distinguishes Cloud and Desktop capabilities | PASS | Runtime policy + demo gates |
| 3 | Download center identifies platform and uses a manifest | PASS | `/desktop/releases`, OS/arch UI, honest unconfigured state |
| 4 | Desktop installs and starts on clean Windows | BLOCKED | Installer built; no clean VM |
| 5 | Desktop is an enhanced product, not a shell | PASS | Same full FastAPI app + embedded Runtime launched by Tauri |
| 6 | Existing features remain intact | PASS | 209 Python tests |
| 7 | Agent executes locally | PASS | Existing Agent process tests + Tauri local Runtime launch |
| 8 | Science executes locally | PASS | Desktop API real child-process regression |
| 9 | Large files remain local | PASS | Storage policy, Cloud rejection, local namespaces |
| 10 | Cloud does not execute Agent/Science | PASS | Backend middleware and API tests |
| 11 | Cloud does not save raw project files | PASS | Cloud raw-route rejection and StorageService rejection |
| 12 | Structured data sync is safe | PASS | Outbox/idempotency/revision/conflict tests |
| 13 | Local service has a security boundary | PASS | Token/Host/Origin/CSRF tests |
| 14 | Upgrade/uninstall do not delete user data | PARTIAL | Installer/data-migration code tested; real uninstall not run |
| 15 | Runtime management | PASS | Download/checksum/signature/install/rollback tests |
| 16 | Updates can recover from failure | PARTIAL | Runtime rollback tested; signed Desktop auto-update not implemented/verified |
| 17 | Test evidence is real | PASS | Python, Rust, browser and launch/build results recorded |
| 18 | Deployment/install/update docs exist | PASS | Required documentation set created |

## Final Status

The Web/Desktop hybrid architecture, execution split, local storage, secure Runtime, Tauri shell, embedded Python Runtime, download/release management, sync, secrets and data protection are implemented and tested.

The product is not yet a publicly distributable signed release because clean-machine installation and Authenticode signing were not available. Docker verification also remains blocked by the missing container runtime.
