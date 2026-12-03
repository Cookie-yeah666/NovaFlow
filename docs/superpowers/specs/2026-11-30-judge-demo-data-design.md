# Judge Demo Data Design

## Intent

Give competition judges a complete, believable StudyForge workspace without
requiring them to import any files. The data must look like it belongs to one
consistent student, while ordinary newly registered users still start empty.

## Approved Product Behavior

- Fixed local demo account: `admin123` / `88888888`.
- Login page displays the demo account and password.
- Demo records belong to owner ID `admin123`.
- Seed only that owner. Other accounts are not populated.
- Seed data is fixed and idempotent: restarting the service does not duplicate it.
- Seed dates are anchored to 2026-11-30 so screenshots and judging are stable.

## Demo Persona

- Name: 林晓舟
- School: 苏州大学计算机科学与技术学院
- Study focus: 数据结构、离散数学、学术英语与检索增强生成

## Required Data

### Today And Calendar

- Six tasks with mixed completed/pending status and priorities.
- Four weekly courses with times, locations, teachers, and assignments.
- Two upcoming exams and three academic-calendar events.
- Completed focus sessions and reading activity.

### Wrong Questions And Question Bank

- One wrong-question book: 离散数学易错题.
- Four wrong questions with real rendered question images and editable answers.
- One training bank: 数据结构训练题库.
- Six practice questions covering trees, graphs, hash tables, and complexity.
- Attempt history with correct, partial, and incorrect results.
- At least two questions due for review.

### Library

- One PDF lecture: 离散数学第三章讲义.
- One Markdown note: 数据结构课堂笔记.
- One text document: Academic-Writing-Checklist.
- Page images, block anchors, notes, highlights, and reading progress.

### Literature

- Three locally imported, traceable research summaries based on real papers.
- Notes, highlights, evidence-matrix entries, reading progress, and a collection.
- Initial literature screen is non-empty only for the demo account.

### AI Conversation

- Two realistic conversations about graph shortest paths and RAG evidence
  tracing.
- Messages clearly stored as an example conversation history.

### Agent Workspace

- Workspace name: C++ 奇偶判断实验.
- `main.cpp`: reads integers and prints ODD/EVEN with input validation.
- `README.md`: build and run instructions.
- `test_cases.txt`: realistic test inputs.
- A task history describing generated code, file changes, and terminal output.
- If a C++ compiler exists, compile and run real test cases. Otherwise preserve
  the code, tests, and a clearly labeled environment-check result.

### Growth

- Goals, portfolio item, self-assessment, and generated report linked to the
  learning, practice, reading, literature, and Agent records above.

## Architecture

Create `app/demo/judge_seed.py` with a single idempotent
`seed_judge_demo(container, owner_id)` entrypoint. It calls existing stores and
services, plus targeted SQLite helpers for event tables without public APIs.
A seed marker table records `seed_version`; running again is a no-op.

Add `tools/seed_judge_demo.py` for explicit reseeding. FastAPI startup calls the
seeder when `STUDYFORGE_JUDGE_DEMO_SEED_ENABLED=true`.

Use configured local demo credentials for the local launcher, and add the same
credentials note to `/login`.

## Non-Goals

- Seeding every newly registered user.
- Creating fake live-model responses.
- Populating hidden experiment or internship modules.
- Changing production database schemas outside additive demo marker storage.
- Replacing user-owned files during a later seed.

## Verification

- Seed a temporary database twice; second run inserts zero new records.
- Verify each primary store contains the required demo records.
- Verify generated PDF and question images load through APIs.
- Verify the C++ workspace contains expected files and task trace.
- Browser-test login with `admin123` and inspect all visible modules.
- Verify a second account remains empty.
