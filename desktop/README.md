# NovaFlow Desktop

The desktop shell launches the existing FastAPI runtime through
`python -m app.desktop.runtime`. The runtime binds to a dynamic loopback port and
writes its port and random token to a local handshake file. The token is passed to
the trusted Tauri bootstrap page through IPC and is never placed on a process
command line or URL.

Development:

```powershell
cd D:\Qoder\studyforge\desktop
npm install
npm run dev
```

Set `STUDYFORGE_PYTHON` when the interpreter is not available as `python`.
Set `STUDYFORGE_PROJECT_ROOT` when the shell is launched from another directory.
