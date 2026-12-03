# Internship Hub P0 Report

Date: 2026-12-03  
Status: internal beta ready; public launch gate not yet passed

## Implemented

- Feature flag: `STUDYFORGE_INTERNSHIP_HUB_ENABLED` defaults to `false`.
- Shared SQLite catalog in `internships.db`.
- Independent connectors for Greenhouse, Lever, Ashby, SmartRecruiters, Workday and Beisen.
- Internship-only ingestion filter using title and employment type.
- Raw salary preservation and monthly-equivalent parsing.
- Required/preferred skill extraction.
- Cross-source duplicate candidates and source-link lifecycle.
- Full-scan-only stale/close transitions.
- Owner-scoped bookmarks that survive closed jobs.
- Explainable 100-point deterministic matching.
- AI intent parsing, hard SQL filtering, candidate-ID validation and rule fallback.
- Native HTML/CSS/JS discovery page with filters, source status, AI rail, detail rail, bookmark and responsive layout.

## Automated Verification

```text
python -m pytest -q tests/test_internship_*.py
88 passed

python tests/browser_internships.py
passed

python tests/browser_internships_flag_off.py
passed

python -m pytest -q --deselect tests/test_growth_third_iteration.py::test_week_month_year_active_days_share_one_rule
635 passed, 1 skipped, 1 deselected
```

The browser checks cover the enabled shell, discovery feed, pagination,
URL-restored filters, AI result chips, detail rail, bookmark toggle,
mobile filter sheet, disabled-feature deep-link fallback, and API feature
gating.

The undeselected full suite currently has one unrelated date-bound
failure:
`tests/test_growth_third_iteration.py::test_week_month_year_active_days_share_one_rule`.
It reproduces in isolation and does not exercise internship code or data.

## Live Isolated Source Probe

The probe wrote only to a temporary data directory.

```text
active jobs in temporary catalog: 1,215
computer live jobs: 291
computer companies: 43
computer source groups: 6
requirements completeness: 56.7%
official link completeness: 100%
salary completeness: 0.41%
duplicate rate by company+title: 1.15%
source groups completing first scan: 4 of 8
greenhouse / lever / ashby: degraded, partial board failure
smartrecruiters / workday / beisen / jd: successful first scan
shixiseng: partial, page limit
```

## Launch Gate

The public feature flag remains off because the P0 gate requires:

- 6 successful source groups;
- at least 20 companies;
- at least 100 live computer internships;
- official-link completeness of 100%;
- duplicate rate below 5%;
- two consecutive successful scans per source.

Current evidence clears the duplicate target and has enough computer
jobs and company breadth, but does not yet satisfy requirements
completeness, salary completeness or two consecutive successful scans.

## Final Review Fixes

- Cross-source exact apply URLs and company/title/city evidence now resolve to one canonical job during sync.
- Unexpected provider JSON is marked incomplete instead of being treated as an empty complete scan.
- FTS input is tokenized so `C++`, parentheses and operators cannot crash search.
- Salary filters now compare monthly equivalents across day/week/month/year values.
- “Shanghai or remote” is evaluated as an OR condition.
- The backend router is mounted only when the feature flag is enabled, and direct frontend routes fall back to “Today” while disabled.
- Filters, category, tab, salary and AI-derived salary state are persisted in the URL and restored after reload.
- The discovery page supports paginated “load more”; mobile filters use an explicit bottom sheet.
- Admin sync requests are queued instead of fetching inside the HTTP request.
- Source leases prevent concurrent workers from syncing the same source.
- The startup worker polls every 30 minutes and refreshes stale or manually queued sources.

## Next Blocking Work

1. Replace or extend company board tokens so at least 20 relevant employers are covered.
2. Add internship-specific sources for SmartRecruiters, Workday and Beisen rather than campus-only boards.
3. Re-run the isolated live probe and confirm the improved duplicate rate.
4. Inspect why the live ATS feeds do not expose salary fields; keep "薪资未说明" visible.
5. Run a second successful sync for each source and verify healthy state.

## Remaining Release Blockers

- Source breadth, salary completeness, dedupe rate and two consecutive
  successful scans still need fresh live verification.
- A cloud deployment must run the worker continuously or configure an
  external scheduler; the local launcher now keeps the worker polling.

These remain behind `STUDYFORGE_INTERNSHIP_HUB_ENABLED=false`.
