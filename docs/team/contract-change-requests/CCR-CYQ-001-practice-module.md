# CONTRACT_CHANGE_REQUEST: CYQ Practice Feature

```text
domain: CYQ study/practice
requested change:
  Add a CYQ-owned practice feature module and a minimal delegation point in
  static/app.js. Add the module stylesheet and script to static/index.html.

why current interface is insufficient:
  The practice page is currently embedded in the shared app.js and cannot be
  changed independently without increasing merge risk for JYJ and ZXY.

current request/response:
  No API change. Existing /learning/libraries, /learning/questions,
  /learning/questions/{id}/attempts, and /exam/* contracts remain unchanged.

proposed request/response:
  Browser loads static/features/study/practice.js before app.js.
  app.js renderPractice delegates to window.StudyForgePracticeFeature.render
  when present and keeps the existing implementation as fallback.

affected owners:
  CYQ implementation and final integration.
  JYJ/ZXY consume only existing app navigation and are not required to change.

backward compatibility:
  Existing practice mode values bank/review/history remain valid.
  A new books mode is additive. Existing exam-bank and demo practice APIs remain.

migration:
  New wrong books use the existing learning_libraries schema.
  No database migration is required.

new tests:
  tests/browser_smoke.py covers tab order, wrong-book creation, exclusive
  single/multi import workspaces, selected import targets, imported-question
  practice, and recognition settings.
```
