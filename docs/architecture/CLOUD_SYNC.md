# Cloud Structured Sync

## Scope

Only structured, validated data syncs. Project files, workspaces, archives, snapshots, Diffs, raw datasets and absolute local paths are rejected before persistence.

## Record Shape

```text
user_id, device_id, project_id, entity_type, entity_id,
revision, idempotency_key, updated_at, deleted_at, payload
```

## Flow

1. A local business mutation writes the structured record and Outbox item in one SQLite transaction.
2. Outbox push uses an idempotency key.
3. The receiver returns the existing result for a duplicate key.
4. Revision and deletion markers are compared.
5. Equal/older remote revisions do not overwrite newer local data.
6. Divergent same-revision or dirty-local data creates an open conflict.
7. Pull uses a monotonically increasing cursor.

## Endpoints

- `GET /api/v1/sync/status`
- `POST /api/v1/sync/outbox`
- `GET /api/v1/sync/outbox`
- `POST /api/v1/sync/remote`
- `GET /api/v1/sync/pull`
- `GET /api/v1/sync/conflicts`

## Forbidden Payload Fields

`content`, `content_base64`, `file`, `file_bytes`, `archive`, `dataset`, `snapshot`, `snapshot_path`, `diff`, `diff_content`, `storage_path`, `local_path`, `database`, and `database_path`.

Windows/Unix absolute paths and path traversal are also rejected.
