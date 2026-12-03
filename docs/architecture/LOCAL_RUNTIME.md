# Desktop Local Runtime

## Startup Sequence

1. Tauri resolves its app data directory and embedded Runtime.
2. Tauri starts `python.exe -m app.desktop.runtime --data-dir <path>`.
3. Python selects an available loopback port and generates a random token.
4. Python writes an atomic handshake file with port, token, PID and URL.
5. Tauri validates that the URL is loopback HTTP, has no query/fragment, and does not contain the token.
6. Tauri creates the WebView at the loopback URL and injects `__STUDYFORGE_RUNTIME_TOKEN__` with an initialization script.
7. Frontend requests add the token header and, for mutations, the Runtime request marker.

The token is never passed as a command-line argument or URL parameter.

## Local API Security

- Host: `127.0.0.1`, `localhost`, or `::1`.
- Origin: same loopback origin, `tauri://localhost`, or `https://tauri.localhost`.
- Token: `X-StudyForge-Runtime-Token`.
- Mutation marker: `X-StudyForge-Runtime-Request: 1`.
- No wildcard CORS.
- Service shutdown terminates the Python process.

## Embedded Runtime

`scripts/desktop/build_runtime.ps1` builds a Windows x64 Python 3.12 embeddable runtime with the application's locked dependencies, `app/`, `static/`, and a runtime manifest.

The Tauri bundle includes it under `resources/runtime`. At startup the shell probes resource layouts that Tauri uses in development and installed builds. System Python is only a development fallback.

## Current Verification

- Raw release executable launched while `STUDYFORGE_PYTHON` pointed to a nonexistent path.
- The child process executable was the packaged `resources/runtime/python.exe`.
- Embedded imports for FastAPI, pandas, SciPy, PyArrow, PyMuPDF, Pillow and cryptography passed.

Clean Windows installation remains a separate BLOCKED acceptance item until tested on a clean VM.
