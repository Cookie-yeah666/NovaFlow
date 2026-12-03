# StudyForge Web Full Release Report

Date: 2026-11-30

Page asset version: `20261130-hotfix3`

## Release Scope

The Web workspace is the primary product surface. All user-facing learning,
practice, question-bank, library, literature, growth, AI-chat, and Agent
workspace flows are open. `data` / experiment and `internships` remain hidden.

The Agent now runs against a per-user server workspace. The runtime role no
longer blocks Agent or raw upload routes in cloud mode. Science execution remains
blocked and hidden.

## Root Causes And Fixes

### Wrong Questions And Question Bank

- Multi-question OCR preserved malformed half-escaped LaTeX. OCR drafts and
  reflow output now pass through deterministic math normalization.
- Single-image import recognized only after save. It now starts an explicit
  visible recognition job, fills the editable structure below the source image,
  and reuses that result when saving.
- Mirroring a question to a learning-library wrong book dropped its media.
  Batch imports now accept and store the image, and the UI transfers the source
  image while mirroring.
- The wrong-book answer textarea was rebuilt when showing the answer without
  retaining the typed value. Input is synchronized into state before rendering,
  and the reference answer is now rendered independently.
- Practice only exposed wrong books. A source selector now supports both wrong
  books and training question banks, with per-question real answer recording.
- Long math text escaped question-card bounds. Cards and metadata now enforce
  `min-width: 0`, wrapping, and clipping boundaries.

### Literature And Unified Model

- Literature and question image models used separate configuration stores.
  The active model profile from the main model settings is now the single source
  for literature text, vision, and image workflows.
- The literature configuration entry opens the main model settings workbench.
  The separate text/vision/OCR literature configuration is no longer exposed.
- Header-less image, page, and PDF requests failed local runtime token checks.
  Asset URLs are now short-lived HMAC-signed URLs scoped to runtime resource
  paths; the runtime token is never placed in the URL.
- PDF text and preview now use original-file range streaming and rendered pages.
  Scanned pages first try local OCR, then fall back to the unified image-capable
  model.
- Built-in catalog entries no longer populate a new library. Existing built-in
  saved rows are removed by a schema migration while locally imported papers are
  retained.

### Library Import

- Text decoding now supports UTF-8, UTF-16 BOM, GB18030, and Big5.
- PDF rendering retains original pages and full document order.
- DOCX paragraph extraction preserves images, indentation, list numbering,
  bullet symbols, hanging indents, and line spacing.
- Format-conversion child processes run through a hidden-window helper with
  stderr retained in runtime logs.
- The progress UI distinguishes upload, file parsing, content processing,
  index writing, success, and failure.

### Reader And UI Regressions

- Knowledge chat now has content-driven height and no oversized empty gap.
- Annotation cards retain horizontal block flow at narrow panel widths.
- Immersive reading covers the full viewport and removes ancestor transforms.
- Cross-paragraph highlights/notes are stored as one `group_id` with multiple
  block ranges and aggregate into one card.
- AI chat preserves single newlines and uses plain-text rendering for user
  messages.
- The thinking spinner has a valid keyframe and a reduced-motion static state.
- Calendar radius and opacity now affect month cells.
- Account settings and recognition drawers use one scroll container with sticky
  headers/actions.
- 8-10px text was removed from the four main stylesheets; the minimum helper
  font size is now 11px.

## Verification

- Full test suite: `494 passed, 1 skipped`.
- Focused Web browser workflow:
  wrong-book image persistence, editable solution process, reference answer,
  question-bank practice and grading, cross-paragraph annotation, model settings,
  calendar sliders, settings scrolling, 11px minimum text, and a cloud-role Agent
  workspace file write plus `python -V` execution.
- Existing browser regression: pass.
- Portal desktop/mobile regression: 9 viewports, no overflow, console, or page
  errors.
- JavaScript syntax checks: pass.
- Formal literature database migrated to schema 7 with zero built-in saved
  papers and zero local papers before user import.

Evidence:

- `.test-artifacts/browser-overhaul-final/wrong-book-practice.png`
- `.test-artifacts/browser-overhaul-final/question-bank-grid.png`
- `.test-artifacts/browser-overhaul-final/question-bank-practice.png`
- `.test-artifacts/browser-overhaul-final/account-settings-scroll.png`
- `.test-artifacts/overhaul-reader-final/immersive-reader.png`

## Not Completed Or Externally Blocked

- No real provider API key was configured in the isolated test environment, so
  live third-party recognition latency and provider-specific image responses
  could not be asserted. The unified credential route, request contract, image
  payload, normalization, and error paths are covered by deterministic tests.
- Scanned PDF OCR on the public Linux server requires a local OCR engine or a
  working image-capable unified model. The model fallback is implemented, but a
  production-key end-to-end call remains to be exercised after the public
  service is configured.
- No Qoder Sites public deployment or forum publication was performed.
- No desktop installer was generated in this round, per the latest instruction.
