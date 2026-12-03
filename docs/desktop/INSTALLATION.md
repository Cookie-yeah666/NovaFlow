# NovaFlow Desktop Installation

## Build

1. Install Rust, MSVC C++ tools, Windows SDK, Node.js, WebView2 and 7-Zip.
2. Run:

```powershell
python scripts/desktop/build_secure_candidate.py `
  --label 0.1.0-beta.1 `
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

The installer includes the embedded Python runtime. It contains FastAPI, scientific dependencies, document-processing dependencies, the application package and static frontend.

System Python is not required by the packaged application. It remains a development fallback only.

The release runtime is built from an explicit application/static whitelist.
It excludes `studyforge_data`, SQLite files, `secrets/master.json`, logs,
workspaces, snapshots and cached bytecode from the source tree.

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
