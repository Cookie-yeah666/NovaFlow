# StudyForge Smart Study Workspace Design

## Intent

Students should move from a screenshot or spoken-style course description to a reliable timetable, read illustrated material without losing context, ask questions while reading, and import questions into the right study collection.

## Goals

- Extract timetable image or prose into editable course drafts with teacher notes and confidence.
- Customize calendar range, visible data, density, radius, and color.
- Preserve page position during notes and AI interactions.
- Support figure-heavy documents through original-page and mixed reading modes.
- Render answers with paragraphs, formulas, code, lists, and citations.
- Support single/multi-question import and explicit destination selection.
- Show achievements based on persisted study activity.

## Non-goals

- Login, teacher approval, literature expansion, or experiment-data expansion.
- Silent import without review.

## Approaches

1. OCR to text then reuse regex: cheap but loses notes and handles prose poorly.
2. Structured extraction contract plus editable preview and local fallback: selected.
3. Full document editor: strong long-term but too risky for this iteration.

## Interaction Design

### Timetable

- Import sheet accepts screenshot, pasted prose, or browser dictation.
- Draft fields: course name, weekday, times, location, weeks, parity, assignment, note, confidence.
- Students edit or exclude rows before import. Clicking a course opens details.
- Calendar supports month/week and independent content toggles.

### Reader

- Hide the source rail or enter immersive mode.
- Text and page views retain page index.
- Multi-page documents can show the current page image inside text mode so figures remain available.
- Selection opens note/explain actions. AI output stays in a docked workspace without remounting the reader.
- Import progress has explicit upload, parse, render, index stages.
- Answers use safe Markdown rendering for headings, lists, code, tables, and common formulas.

### Question Import

- Choose single or multi-question first.
- Choose an existing wrong/training collection or create one inline.
- Single import supports image OCR and manual correction. Multi-import preserves file/OCR flows.
- Commit only after validation.

### Achievements

- Derive reading, focus, task, practice, correction, active-day, and streak records from persisted events.
- Show progress and recent activity without arbitrary badges.

## Constraints

- Vision extraction requires a configured vision model.
- Local text parsing remains available for structured prose.
- Browser speech recognition degrades cleanly.
- Existing exam and library schemas stay backward compatible.

## Acceptance

- The supplied timetable prose and screenshots produce editable, note-rich drafts.
- Reader position remains stable after AI and note actions.
- Single and multi-question imports land in the selected collection.
- Existing tests stay green and new browser flows pass.
