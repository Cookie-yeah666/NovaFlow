# Windows Desktop Build

## Prerequisites

- Windows 10/11 x64
- Node.js and npm
- Rust stable MSVC toolchain
- Visual Studio C++ build tools
- Windows SDK
- WebView2

## Build

```powershell
.\scripts\desktop\build_runtime.ps1 -Force
cd desktop
npm install
npx tauri build
```

For a signed manifest:

```powershell
.\scripts\desktop\build_windows.ps1 `
  -RuntimeArchive D:\release\studyforge-runtime.zip `
  -SigningKey D:\secure\ed25519-private.pem
```

## Verified Output

- `studyforge-desktop.exe`
- MSI with embedded Runtime
- NSIS setup executable with embedded Runtime
- Rust handshake tests
- Raw release startup using packaged `python.exe` with an invalid system Python path

The generated Windows binaries are not Authenticode-signed.
