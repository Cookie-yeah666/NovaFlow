# StudyForge UI and Product Optimization Design

## Intent

Refine StudyForge around the real daily student workflow: choose a task, focus, attend a course, manage real tasks, ask a normal AI question, inspect the timetable, import practice questions, and understand actual growth. Existing APIs and data stores remain the source of truth.

## Approaches

### Chosen: product-wide domain fixes plus focused UI evolution

Fix local-date calculations, course identity/conflict handling, normal-chat routing, calendar notes and site-history persistence first. Then reshape existing pages using the current native HTML/CSS/JS system.

This preserves data and feature behavior while addressing the task book's actual failures.

### Rejected: page-only redesign

It would leave incorrect focus totals, duplicate courses, overlapping timetable blocks, Agent logs in normal chat and repeated real-time growth analysis.

### Rejected: frontend framework rewrite

It would duplicate current components and increase regression risk without improving the required behavior.

## Product Decisions

- Today shows today's course instances only. The duplicate semester-wide “我的课程” widget is removed from Today.
- Course rows represent a course identity with multiple sessions. Identity uses normalized name plus teacher, optional course code, teaching class and credits.
- Courses with compatible identity merge sessions and week numbers. Different teacher/code/class do not merge.
- Overlapping sessions in overlapping effective weeks are rejected on create, edit and import.
- Calendar notes use the existing academic calendar records, with direct add/edit/delete from the agenda strip.
- Normal AI chat calls `/api/v1/learning/ai/chat`; Agent tasks are used only for explicit local/server workspace execution.
- Cloud Web always uses lightweight chat and shows the 2-core/2-GB Desktop limitation when an execution environment is selected.
- Growth navigation keeps Overview, Footprint, Achievements and Reports. Capability, goals and portfolio backend records remain stored for compatibility but are removed from navigation and cross-links.
- Growth Overview uses a cached/skeleton-first read path and only two trend metrics: focus minutes and active days.
- Internships are removed from navigation, routing and cross-links.
- Account, workspace and model settings become one two-column “账号与设置” experience.
- The only sidebar utilities are “账号与设置” and “获取 Desktop”.

## Visual Direction

Keep the existing editorial teal-and-paper identity. Reduce decorative lines, large dark text inputs and identical card density.

Palette:

- Ink: `#163b36`
- Paper: `#f5f7f2`
- Teal: `#216c5d`
- Sage: `#a9c8bb`
- Risk amber: `#b47724`
- Risk red: `#a74337`

Layout:

- Today: asymmetric 2/1 grid, with focus as the primary action and compact vertical schedule cards.
- Calendar: stable left timetable and fixed right control rail.
- Practice: two-column intake surface with image and AI text analysis side by side.
- Settings: 28% navigation rail, 72% content panel.
- Growth: one compact metrics band and one dominant activity grid instead of many equal cards.

## Non-Goals

- Deleting underlying growth APIs or user records.
- Adding a new frontend framework.
- Changing the focus timer's main interaction.
- Faking AI responses or growth statistics.
