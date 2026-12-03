# StudyForge Web/Desktop Implementation Roadmap

## Delivery Order

1. Runtime role policy and Cloud execution/file rejection.
2. Unified StorageService with legacy-path compatibility.
3. Structured sync outbox and conflict policy.
4. Hardened local FastAPI runtime.
5. Tauri 2 desktop shell and lifecycle integration.
6. Runtime Manager and release manifests.
7. Agent/Science local execution policy integration.
8. Web capability states, demo gates, and official download center.
9. Update, migration, data protection, and release tooling.
10. Full test, browser, packaging, security, and acceptance reports.

## Environment-Dependent Gates

| Gate | Current State |
|---|---|
| Python API and tests | Available |
| Browser testing | Available with Playwright and installed Edge/Chrome |
| Node/npm | Available |
| Tauri Rust build | Blocked until Rust/Cargo is installed |
| Signed installer | Blocked until signing credentials are explicitly supplied |
| Real Docker sandbox | Blocked until Docker/Podman and a Linux container backend are available |
| Clean Windows install test | Not available on this host |

## Release Rules

- Source, tests, and documentation can be committed.
- User data and historical backups are excluded from release archives.
- The application version, Runtime version, project dependency version, and database schema version are separate fields.
- A build is not called installed, signed, or production-ready unless the corresponding test was actually executed.
