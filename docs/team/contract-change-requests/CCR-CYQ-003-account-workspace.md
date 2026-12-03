# CONTRACT_CHANGE_REQUEST: Account, Profile, Preferences, and Today Layout

```text
domain: shared account shell + CYQ workspace
requested change:
  Add one seeded student account, persistent login sessions, editable profile,
  workspace visibility preferences, and configurable Today grid order/spans.

why:
  Refresh must not lose wrong books or imported question banks. A stable
  student_id owner is required for persistence and account-bound settings.

proposed contract:
  LocalAccountStore persists password hash, profile, preferences, and sessions
  in auth.db. Middleware resolves studyforge_session first and anonymous
  experience second. Existing routes continue to use get_current_user.

new endpoints:
  POST /api/v1/experience/login
  POST /api/v1/experience/logout
  PATCH /api/v1/experience/me
  GET/PUT /api/v1/experience/preferences

migration:
  Additive auth.db tables for users and sessions.

tests:
  Seeded login, profile/preferences persistence, logged-in wrong-book reload,
  navigation visibility reload, Today layout width/order, and full Playwright.
```
