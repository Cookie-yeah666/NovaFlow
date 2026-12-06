# NovaFlow Versioning and Rollback

## Current version

The current development baseline is `0.4.0`.

This version is an internal integration baseline. It does not imply that the
product is ready for external production use. A committed release and Git tag
are created only when the project owner explicitly approves publishing.

## Version format

NovaFlow uses `MAJOR.MINOR.PATCH`:

- `PATCH`: compatible bug, UI, wording, performance, or security fixes.
- `MINOR`: compatible new features, modules, optional APIs, or settings.
- `MAJOR`: incompatible API, identity, storage, synchronization, or data-format
  changes.

The source of truth is the repository-root `VERSION` file. Before every release,
all other version declarations must match it.

## Release procedure

1. Merge all intended feature pull requests into `main`.
2. Run the full relevant test suite.
3. Run `python scripts/release/check_version.py`.
4. Build the Windows desktop package from a clean source export.
5. Verify the installer version, application health response, source inventory,
   and database exclusions.
6. Update `CHANGELOG.md` and the product changelog page.
7. Create one release commit with the approved version.
8. Create an annotated local tag named `v<VERSION>`.
9. Push the release commit and tag only after explicit owner approval.

Example:

```powershell
python scripts/release/check_version.py
git tag -a v0.4.0 -m "NovaFlow v0.4.0"
git push origin main
git push origin v0.4.0
```

Do not create a version bump for every commit or pull request. A version belongs
to a release boundary.

## Publishing gate

Pushing source code, publishing an installer, and creating a GitHub Release are
separate actions. Codex must not perform any of them unless the project owner
explicitly requests publication of the named version.

## Rollback rules

Git rollback restores source code. It does not restore local databases, uploaded
documents, generated workspaces, snapshots, or user files.

### Before a feature is merged

- Keep the pull request unmerged.
- Push a corrective commit to the feature branch.
- If the branch cannot be repaired safely, close it and start a new branch from
  the last known-good `main`.

### After a feature is merged

Use a revert commit or a rollback pull request:

```powershell
git switch main
git pull --ff-only
git switch -c rollback/<problem>
git revert <commit-or-merge-commit>
git push -u origin rollback/<problem>
```

Do not use `git reset --hard`, `git clean -fd`, force-push `main`, or rewrite
shared history.

### After a version tag is published

Published tags are immutable. Revert the faulty commit and release a new patch
version. For example, if `v0.3.0` has a defect, keep its tag and publish
`v0.3.1` after the revert.

### Database and user-data failures

Stop writes, preserve the affected files, and use the documented database
backup or rollback procedure. Never use a code rollback as a substitute for a
database recovery plan.

## Release identification

Every approved release must be identifiable by all of the following:

- `VERSION` and every synchronized package version.
- A `CHANGELOG.md` entry.
- An annotated Git tag.
- The GitHub commit SHA.
- The generated release manifest and SHA-256 checksums, when installers exist.
