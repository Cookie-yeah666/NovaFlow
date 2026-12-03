# Desktop Troubleshooting

## Runtime does not start

Check:

1. The bundled `resources/runtime/python.exe` exists.
2. The Tauri resource directory contains the Runtime package.
3. The handshake file exists under `<UserData>/runtime/handshake.json`.
4. Port 0 binding is allowed by local security software.
5. No stale process holds the data directory.

## API 401

The frontend is missing the in-memory Runtime token. Start the app through the Tauri shell; do not navigate to the dynamic local port directly.

## API 403 local_origin_rejected

Open NovaFlow through Tauri. Arbitrary websites are intentionally denied access to the local Runtime.

## Runtime checksum or signature failure

Delete the partial download and request the official manifest again. Do not bypass signature validation.

## Database migration failure

The migration tool restores its checkpoint automatically. If startup still fails, preserve the database and checkpoint files and use the recovery tooling rather than deleting either.

## User data relocation failure

The source directory is retained. Validate free space, close all NovaFlow processes and retry. Do not delete the source until the target has passed hash verification.
