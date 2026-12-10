# NovaFlow Desktop Installation

## Build

1. Install Rust, MSVC C++ tools, Windows SDK, Node.js, WebView2 and 7-Zip.
2. Run:

```powershell
python scripts/desktop/build_secure_candidate.py `
  --label 0.6.0 `
  --output-root release
```

The secure builder creates a new isolated staging directory. It does not reuse
the previous `target/release` directory and does not overwrite the old installer.

The final NSIS and MSI installers, runtime manifest, source inventory, installer
audit, release manifest and SHA-256 file are written beneath:

```text
release/novaflow-<label>-<timestamp>/
```

Publishing is blocked if `installer-audit.json` reports any database, secret,
user file, development credential or unexpected runtime resource.

## Runtime

The installer includes the embedded Python runtime, Node.js `24.18.0` and a
LibreTV `2.24.1` standalone build. It contains FastAPI, scientific dependencies,
document-processing dependencies, the application package, the native watch
frontend, the compatibility sidecar and all required license manifests.

System Python and Node.js are not required by the packaged application. They
remain development and build prerequisites only.

The secure candidate builder reuses the prepared Python base and installs the
desktop dependency constraints from `desktop/runtime/constraints.txt`. This
keeps the embedded ASGI stack reproducible; do not replace it with an
unconstrained latest-version install.

The release runtime is built from explicit application, static and LibreTV
whitelists.
It excludes `studyforge_data`, SQLite files, `secrets/master.json`, logs,
workspaces, snapshots and cached bytecode from the source tree.

Run `python scripts/desktop/smoke_libretv_sidecar.py` after rebuilding the
runtime to verify that the bundled Node.js executable can start the packaged
LibreTV standalone entrypoint and that its health endpoint responds.

## Data Locations

- Program: Tauri installation directory.
- User data: the Tauri app-data compatibility directory remains named `studyforge` so existing local data can still be found.
- WebView profile and cookies: the `webview` directory inside the same user-data root.
- Runtime: bundled under the application resources.
- API-key keyring: `<UserData>/secrets/master.json`.

The installer contains no account or keyring. On first launch, the current
Windows user creates a new local NovaFlow account. Development demo
credentials are only created when their three environment variables are
explicitly supplied by a developer.

## Uninstallation

The generated NSIS reference script removes the program directory only. It does not remove app data or user projects.

A clean Windows local-user or VM installation remains a required manual
acceptance step. Testing in the current Windows user with redirected installation
and data directories does not replace that check.
