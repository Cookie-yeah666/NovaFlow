# StudyForge Data Classification

## Cloud-Allowed Structured Data

| Class | Examples | Cloud Persistence |
|---|---|---|
| Identity | user ID, student ID, display name, account preferences | Allowed |
| Learning plan | courses, tasks, calendar, exam metadata, study sessions | Allowed |
| Practice | question text, attempts, mastery, review state | Allowed when user ownership and content policy permit |
| Growth | achievements, goals, portfolio references, reports based on structured records | Allowed |
| Project metadata | project ID, name, tags, status, timestamps, device ID | Allowed |
| Sync metadata | revision, idempotency key, deletion marker, entity type | Required |
| Release metadata | versions, hashes, signatures, download URLs | Public/allowed |

## Desktop-Only Data

| Class | Examples | Cloud Rule |
|---|---|---|
| Project source | repositories, source files, archives | Never upload |
| Agent workspace | files, tool output, prompts containing source | Never upload |
| Agent history | snapshots, Diffs, rollback data, local terminal logs | Never upload |
| Library source | PDF/DOC/DOCX/images and extracted page images | Never upload by default |
| Science source | datasets, Excel/CSV/Parquet, research assets | Never upload |
| Science outputs | figures, reports, analysis files | Desktop unless user explicitly exports a permitted result |
| Runtime | Python/Node/Git bundles, dependencies, caches | Never upload |
| Local machine state | absolute paths, database files, machine logs | Never upload |

## Key Material

- API keys are secrets and never returned to browser clients.
- API keys never enter agent terminal environments.
- Local secrets use an OS-supported secure store.
- Cloud secrets use a deployment-level secret store and user-bound encryption.
- Key rotation and deletion invalidate old ciphertext.

## Display Rules

- Demonstration data is labelled “演示数据”.
- Estimated or derived values are labelled with their source.
- Local-only warnings state that cloud cannot recover local files.
- A missing model or runtime is shown as a configuration action, not fabricated readiness.
