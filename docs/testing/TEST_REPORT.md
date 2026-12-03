# StudyForge Test Report

Test date: 2026-11-27

## Environment

- Windows x64
- Python 3.14 development host
- Embedded Runtime Python 3.12.10
- Node.js 24.18.0
- Rust 1.100.0 MSVC
- WebView2 158
- Docker/Podman: unavailable

## Python Suite

Command:

```text
python -m pytest -q
```

Result before final documentation:

```text
209 passed, 3 warnings
```

Warnings:

- Starlette/httpx deprecation.
- SciPy precision warning on nearly identical test values.
- TestClient timeout argument deprecation.

## Rust / Tauri

```text
cargo test --manifest-path desktop/src-tauri/Cargo.toml
```

Result: 2 handshake safety tests passed.

```text
npm run build
```

Result with embedded Runtime:

- MSI: approximately 265.34 MiB.
- NSIS: approximately 166.03 MiB.

Raw release startup with `STUDYFORGE_PYTHON` set to a nonexistent executable:

- Desktop process remained running.
- Child executable was `target/release/resources/runtime/python.exe`.
- Command contained no runtime token.

## Browser

`tests/browser_web_desktop_boundary.py` passed:

- Cloud role detected.
- All primary navigation visible.
- Agent displayed labelled demo state.
- Download center displayed honest “not published” state.
- Science displayed labelled local-only demo.
- Page remained usable at 1024×768.

## Focused Tests

- Storage: 8 passed.
- Sync: 7 passed.
- Desktop runtime security: 5 passed.
- Runtime Manager: 5 passed.
- Data protection: 5 passed.
- Cross-platform secrets: 4 passed.
- Cloud/Desktop execution split: 2 passed.
- Database backup/restore tool: 1 passed.

## Blocked

- Docker image build/run: no Docker/Podman or WSL Linux distribution.
- Clean Windows installation: not performed on a clean VM.
- Authenticode public signing: no formal certificate authorized.
- Public cloud deployment: no DNS/domain/production credentials or approval.
