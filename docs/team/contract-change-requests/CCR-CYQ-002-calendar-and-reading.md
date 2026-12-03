# CONTRACT_CHANGE_REQUEST: Academic Calendar and Page Reading Activity

```text
domain: CYQ study workspace + growth
requested change:
  Add fourth calendar source "academic", independent academic-calendar CRUD,
  course editing, internship navigation, achievement stars, and first-view
  page reading activity.

why:
  Students need school-wide holidays and milestones alongside courses/tasks;
  imported calendar entries must be corrected after AI extraction. Reading
  achievements must reflect pages actually viewed rather than whole imports.

API changes:
  GET/POST /api/v1/learning/academic-calendar
  POST /api/v1/learning/academic-calendar/extract
  PATCH/DELETE /api/v1/learning/academic-calendar/{id}
  PATCH /api/v1/learning/courses/{id}
  POST /api/v1/learning/activity/reading

cross-domain seam:
  The library reader calls the public reading-activity endpoint with
  document_id, page, and char_count. It does not write CYQ tables directly.
  CYQ does not read library storage for achievements.

affected owners:
  CYQ owns implementation and integration.
  JYJ only needs to keep the public reader event call.

backward compatibility:
  Existing calendar filters remain. Academic is additive.
  Existing library and course APIs remain unchanged.

migration:
  Additive SQLite tables learning_academic_events and learning_reading_pages.

tests:
  API extraction/import/update/delete, unique page-count accounting,
  course edit, full pytest, and Playwright academic import/edit flow.
```
