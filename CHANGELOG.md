# Changelog

All release versions follow `MAJOR.MINOR.PATCH`. Published version identifiers
are immutable; corrections are made with a new patch version.

## [0.6.0] - 2026-12-10

### Added

- Added a three-pane browser Coding Agent workbench for a folder explicitly authorized through Chrome or Edge. The workbench lists files, previews edits, writes text files locally, verifies the result, and can undo session changes.
- Added direct text-file creation with a preview and confirmation in the Desktop Runtime Agent, and exposed the current project file tree on its left side.
- Added a versioned, detailed v0.5.0 user manual to the repository.

### Changed

- Separated browser-local folders from cloud-hosted Agent projects and Desktop Runtime projects in the AI interface.
- Synchronized the source and Desktop version declarations on `0.6.0`.

### Release status

- Source release and Git tag. A Windows installer is not included in this release.
- Browser-local natural-language automation currently handles explicit text-file creation; it is not the official OpenAI Codex engine or a local terminal.

## [0.5.0] - 2026-12-07

### Changed

- Reworked the study practice page into capture, manage, practice, and review stages.
- Added a readable mobile calendar agenda and kept the AI chat composer visible on mobile.
- Refined the knowledge, literature, science, growth, and today page hierarchy.
- Added a clear path from experiment reading to creating a data project.
- Synchronized the source and Desktop version declarations on `0.5.0`.

### Release status

- Source release and Git tag. A Windows installer is not included in this release.

## [0.4.0] - 2026-12-07

### Changed

- Reorganized the life workspace around today, recording, review, and discovery.
- Refined the habit, finance, and watch interfaces while preserving existing data and workflows.
- Grouped study navigation into learning, research, and growth.
- Added a campus service directory for the existing card, network, leave, lost-and-found, and feedback pages.
- Aligned the backend, Desktop, build defaults, documentation, and version checks on `0.4.0`.

### Release status

- Source release and Git tag. A Windows installer is not included in this release.

## [0.3.0] - 2026-12-06

### Added

- Integrated the latest life-workbench improvements, structured finance tools,
  habit tracking, and native media workflow updates.
- Updated the public README and release metadata for the new development
  baseline.

### Changed

- Raised the product version from `0.2.0` to `0.3.0`.
- Synchronized the backend, Desktop package, Tauri application, release tools,
  API guide, and automated version test on `0.3.0`.

### Release status

- This version is the current internal integration baseline.
- The GitHub commit and `v0.3.0` tag are created as one approved release action.

## [0.2.0] - 2026-12-04

### Added

- Established the integrated four-person development baseline for learning,
  literature, science, internships, office, life, growth, and desktop work.
- Added one authoritative version file and a cross-project version consistency
  check.
- Documented the release, tagging, and rollback process.

### Changed

- Synchronized the backend, desktop package, Tauri application, release tools,
  and API guide on version `0.2.0`.

### Release status

- This version is an internal development baseline.
- The GitHub commit and `v0.2.0` tag are created only after explicit release
  approval.

## [0.1.0] - 2026-11-25

- Initial integrated NovaFlow learning workspace baseline.
