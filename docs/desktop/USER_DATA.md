# Desktop User Data

## Ownership

Student project files, Agent workspaces, Science datasets/assets, Library attachments, snapshots, local databases and API-key keyrings belong to the local user data area.

They are not backed up to NovaFlow Cloud. If the device or disk is lost without an independent backup, NovaFlow cannot restore those files.

## Relocation

`UserDataRelocation` performs:

1. Source manifest with sizes and SHA256.
2. Symbolic-link rejection.
3. Free-space check.
4. Staged copy.
5. Per-file hash verification.
6. Source change detection.
7. Atomic target switch where supported.
8. Source retention.
9. Marker-based rollback.

Changing one configuration value does not constitute relocation.

## Database Migration

`DatabaseMigration` uses SQLite backup for a recovery checkpoint, transactional migration, `PRAGMA user_version`, post-migration `quick_check`, and automatic restore of the checkpoint if any step fails.

## Deletion

Normal project deletion uses module recycle/trash semantics. Permanent cleanup requires explicit confirmation. Uninstall scripts do not recursively remove user data.
