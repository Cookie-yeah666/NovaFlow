# Life Finance Native Rebuild Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rebuild Actual Budget's user-facing personal-finance capabilities as a native NovaFlow life workspace, preserving existing bookkeeping data.

**Architecture:** Add a focused `app/finance` domain over new `finance_*` tables in `life.db`, with pure budget/rules/schedule/report engines and aggregate-level transactions. Expose a versioned FastAPI router and mount a modular vanilla-JavaScript finance workspace from the existing life section.

**Tech Stack:** Python 3.12, FastAPI, Pydantic 2, SQLite, pytest, vanilla HTML/CSS/JavaScript, Playwright, existing NovaFlow structured sync.

**Spec:** `docs/superpowers/specs/2026-12-04-life-finance-actual-port-design.md`

## Global Constraints

- Money is stored as integer minor units; never use floats for persisted amounts.
- Business dates are `YYYY-MM-DD`; timestamps are UTC ISO 8601.
- Every persisted finance resource is isolated by `owner_id`.
- Existing `life_transactions` and `life_budgets` stay intact until an explicit later cleanup release.
- Migration is idempotent, transactional and rolls back on any failed validation.
- Do not copy Actual source, visual assets, translations or CRDT implementation.
- Experimental features are implemented behind a default-off account preference.
- Bank credentials never enter frontend payloads, logs or structured cloud sync.
- No placeholder data may appear as real financial information.
- Existing unrelated dirty-worktree changes must remain untouched.
- Do not commit automatically; the user's current worktree contains mixed uncommitted work.

## Review Focus

- Re-running migration must not duplicate transactions, categories, budgets or payment accounts.
- Zero, negative, maximum and sub-cent inputs must be represented consistently without floating-point drift.
- Split totals and paired transfers must remain atomic when a write partially fails.
- Month boundaries, rollover and credit-account activity must not produce double counting.
- Concurrent edits or stale sync revisions must surface a conflict rather than silently overwrite.

---

### Task 1: Finance Models and Money Rules

**Files:**
- Create: `app/finance/__init__.py`
- Create: `app/finance/models.py`
- Test: `tests/test_finance_models.py`

**Interfaces:**
- Produces: `FinanceError(message, *, code, status_code)`
- Produces: `to_minor(value: str | int | float | Decimal, decimals: int = 2) -> int`
- Produces: Pydantic models `BudgetCreate`, `AccountCreate`, `CategoryCreate`, `PayeeCreate`, `TagCreate`, `TransactionCreate`, `TransactionSplit`, `BudgetAllocationUpdate`.

- [ ] **Step 1: Write failing tests for integer minor-unit conversion and invalid money inputs**

```python
def test_to_minor_rounds_plain_decimal_to_cents():
    assert to_minor("28.50") == 2850


@pytest.mark.parametrize("value", ["0", "0.00", "0.001", "", "nan"])
def test_transaction_amount_rejects_zero_or_invalid_values(value):
    with pytest.raises(FinanceError):
        TransactionCreate(
            budget_id="budget-1", account_id="account-1",
            occurred_on="2026-12-05", amount=value,
        )
```

- [ ] **Step 2: Run the model tests and verify RED**

Run: `python -m pytest tests/test_finance_models.py -q`  
Expected: FAIL because `app.finance.models` does not exist.

- [ ] **Step 3: Implement `FinanceError`, `to_minor`, and the initial Pydantic request models**

Use `Decimal(str(value))`, reject non-finite values, enforce at most the configured
currency decimals, and require a positive transaction magnitude.

- [ ] **Step 4: Run the model tests and verify GREEN**

Run: `python -m pytest tests/test_finance_models.py -q`  
Expected: all tests pass.

### Task 2: Finance Schema and Store Initialization

**Files:**
- Create: `app/finance/store.py`
- Test: `tests/test_finance_store.py`

**Interfaces:**
- Produces: `FinanceStore(db_path: Path)`
- Produces: `FinanceStore.initialize() -> None`
- Produces: `FinanceStore.transaction()` context manager yielding a typed SQLite connection.
- Produces: schema version row in `finance_schema_meta`.

- [ ] **Step 1: Write failing schema tests**

```python
def test_store_creates_budget_account_and_transaction_tables(tmp_path):
    store = FinanceStore(tmp_path / "life.db")
    store.initialize()
    names = store.table_names()
    assert "finance_budgets" in names
    assert "finance_accounts" in names
    assert "finance_transactions" in names


def test_store_sets_finance_schema_version(tmp_path):
    store = FinanceStore(tmp_path / "life.db")
    store.initialize()
    assert store.schema_version() == 1
```

- [ ] **Step 2: Run tests and verify RED**

Run: `python -m pytest tests/test_finance_store.py -q`  
Expected: FAIL because `FinanceStore` is missing.

- [ ] **Step 3: Implement schema initialization**

Create `finance_budgets`, account/category groups, accounts, categories, payees,
tags, transaction headers/splits/tag links, budget allocations/carryovers,
rules, schedules, import sessions/mappings, reports, preferences, bank
connections, migration map and sync conflicts.

- [ ] **Step 4: Run tests and verify GREEN**

Run: `python -m pytest tests/test_finance_store.py -q`  
Expected: all tests pass.

### Task 3: Legacy Finance Migration

**Files:**
- Create: `app/finance/migration.py`
- Modify: `app/finance/store.py`
- Test: `tests/test_finance_migration.py`

**Interfaces:**
- Produces: `migrate_legacy_finance(store: FinanceStore, owner_id: str, backup_path: Path | None) -> MigrationResult`
- Produces: `MigrationResult(inserted_transactions: int, migrated_budget: bool, already_migrated: bool)`
- Consumes: legacy tables `life_transactions`, `life_budgets`.

- [ ] **Step 1: Write failing migration tests with hand-checked legacy fixtures**

```python
def test_migration_preserves_amounts_categories_and_date(tmp_path):
    seed_legacy_finance(tmp_path / "life.db")
    result = run_finance_migration(tmp_path / "life.db", owner_id="student-a")
    data = read_finance_state(tmp_path / "life.db", "student-a")
    assert result.inserted_transactions == 2
    assert [(row["occurred_on"], row["amount_minor"]) for row in data["transactions"]] == [
        ("2026-12-01", 100000), ("2026-12-02", -2850)
    ]
    assert data["budget_minor"] == 80000


def test_migration_second_run_is_idempotent(tmp_path):
    path = tmp_path / "life.db"
    seed_legacy_finance(path)
    run_finance_migration(path, owner_id="student-a")
    result = run_finance_migration(path, owner_id="student-a")
    assert result.already_migrated is True
    assert read_finance_state(path, "student-a")["transaction_count"] == 2
```

- [ ] **Step 2: Run tests and verify RED**

Run: `python -m pytest tests/test_finance_migration.py -q`  
Expected: FAIL because migration module is missing.

- [ ] **Step 3: Implement backup, default budget/account/categories and migration map**

Use one transaction, stable legacy IDs in `finance_migration_map`, and a
count/amount reconciliation before commit. Migrate the global budget into the
current month plus a disabled-by-default monthly automation record.

- [ ] **Step 4: Run tests and verify GREEN**

Run: `python -m pytest tests/test_finance_migration.py -q`  
Expected: all tests pass.

### Task 4: Compatibility Service and Life Overview

**Files:**
- Create: `app/finance/service.py`
- Modify: `app/deps.py`
- Modify: `app/life/service.py`
- Test: `tests/test_finance_compatibility.py`
- Test: `tests/test_life_service.py`

**Interfaces:**
- Produces: `FinanceService(store, legacy_db_path)`
- Produces: `FinanceService.overview(user: AuthUser, month: str | None) -> dict`
- Produces: `FinanceService.legacy_finance(user: AuthUser, month: str | None) -> dict`
- Container exposes `ApplicationContainer.finance`.

- [ ] **Step 1: Write failing compatibility and overview tests**

```python
def test_legacy_finance_matches_income_expense_and_category_total(tmp_path):
    service = build_finance_service(tmp_path)
    payload = service.legacy_finance(user(), "2026-12")
    assert payload["income"] == 1000.0
    assert payload["expense"] == 28.5
    assert payload["category_totals"] == [{"category": "餐饮", "amount": 28.5}]


def test_life_overview_uses_finance_service_without_legacy_query(tmp_path):
    data = build_container_with_finance(tmp_path).life.overview(user())
    assert data["balance"] == 971.5
```

- [ ] **Step 2: Run tests and verify RED**

Run: `python -m pytest tests/test_finance_compatibility.py tests/test_life_service.py -q`  
Expected: FAIL because `FinanceService` is missing.

- [ ] **Step 3: Implement service, DI wiring and compatibility response**

The compatibility response keeps old field names and decimal JSON values while
reading new `finance_*` aggregates.

- [ ] **Step 4: Run tests and verify GREEN**

Run: `python -m pytest tests/test_finance_compatibility.py tests/test_life_service.py -q`  
Expected: all tests pass.

### Task 5: Envelope and Tracking Budget Engine

**Files:**
- Create: `app/finance/budget_engine.py`
- Test: `tests/test_finance_budget_engine.py`

**Interfaces:**
- Produces: `compute_envelope_month(budgeted_minor: int, activity_minor: int, carryover_minor: int, adjustment_minor: int = 0) -> int`
- Produces: `compute_tracking_month(planned_minor: int, activity_minor: int) -> int`
- Produces: `apply_credit_carryover(payment_minor: int, budgeted_payment_minor: int) -> int`

- [ ] **Step 1: Write failing budget-boundary tests**

```python
def test_envelope_available_combines_carryover_budget_and_activity():
    assert compute_envelope_month(50000, -12500, 7500) == 45000


def test_tracking_difference_is_plan_minus_actual():
    assert compute_tracking_month(50000, 42000) == 8000


def test_credit_carryover_never_returns_negative_payment_requirement():
    assert apply_credit_carryover(12500, 5000) == 0
```

- [ ] **Step 2: Run tests and verify RED**

Run: `python -m pytest tests/test_finance_budget_engine.py -q`  
Expected: FAIL because module is missing.

- [ ] **Step 3: Implement pure integer functions**

No database access or clock reads.

- [ ] **Step 4: Run tests and verify GREEN**

Run: `python -m pytest tests/test_finance_budget_engine.py -q`  
Expected: all tests pass.

### Task 6: Account, Category, Payee and Tag APIs

**Files:**
- Modify: `app/finance/store.py`
- Modify: `app/finance/service.py`
- Create: `app/api/routes_finance.py`
- Modify: `app/api/__init__.py`
- Modify: `app/main.py`
- Test: `tests/test_finance_resources_api.py`

**Interfaces:**
- Produces CRUD endpoints under `/api/v1/finance`.
- Produces owner-isolated list filters and stable IDs.
- Produces `DELETE /accounts/{id}` with reject-or-reassign semantics.

- [ ] **Step 1: Write failing API tests**

```python
def test_account_create_and_user_isolation(client):
    account = client.post("/api/v1/finance/accounts", json=payload()).json()
    assert account["name"] == "现金"
    other = authenticated_client("other")
    assert other.get(f"/api/v1/finance/accounts/{account['id']}").status_code == 404


def test_delete_account_with_transactions_requires_reassignment(client):
    response = client.delete("/api/v1/finance/accounts/account-1")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "account_in_use"
```

- [ ] **Step 2: Run tests and verify RED**

Run: `python -m pytest tests/test_finance_resources_api.py -q`  
Expected: 404 for missing routes.

- [ ] **Step 3: Implement store methods, service validation and router**

Use Pydantic responses with money values serialized as decimal strings plus
their minor-unit value.

- [ ] **Step 4: Run tests and verify GREEN**

Run: `python -m pytest tests/test_finance_resources_api.py -q`  
Expected: all tests pass.

### Task 7: Transaction, Split, Transfer and Reconciliation Engine

**Files:**
- Create: `app/finance/transaction_engine.py`
- Modify: `app/finance/store.py`
- Modify: `app/finance/service.py`
- Modify: `app/api/routes_finance.py`
- Test: `tests/test_finance_transactions_api.py`
- Test: `tests/test_finance_transaction_engine.py`

**Interfaces:**
- Produces: `validate_splits(total_minor: int, splits: Sequence[int]) -> None`
- Produces transaction create/update/delete and bulk endpoints.
- Produces transfers with `transfer_group_id`, paired accounts and compensating rollback.
- Produces reconciliation run/lock/unlock endpoints.

- [ ] **Step 1: Write failing split and transfer tests**

```python
def test_split_total_must_equal_parent_amount():
    with pytest.raises(FinanceError, match="拆分金额"):
        validate_splits(-10000, [-3000, -6999])


def test_transfer_creates_two_balanced_transactions(client):
    result = client.post("/api/v1/finance/transfers", json={
        "from_account_id": "cash", "to_account_id": "bank",
        "amount": "100.00", "occurred_on": "2026-12-05"
    }).json()
    assert sum(item["amount_minor"] for item in result["transactions"]) == 0


def test_reconciled_transaction_cannot_be_edited_without_unlock(client):
    response = client.patch("/api/v1/finance/transactions/reconciled-1", json={"note": "x"})
    assert response.status_code == 409
```

- [ ] **Step 2: Run tests and verify RED**

Run: `python -m pytest tests/test_finance_transaction_engine.py tests/test_finance_transactions_api.py -q`  
Expected: FAIL because engine and routes are missing.

- [ ] **Step 3: Implement atomic transaction writes and reconciliation guards**

Use one SQLite transaction for parent, splits, tags and transfer peers.

- [ ] **Step 4: Run tests and verify GREEN**

Run: `python -m pytest tests/test_finance_transaction_engine.py tests/test_finance_transactions_api.py -q`  
Expected: all tests pass.

### Task 8: Search, Filters, Bulk Actions and Duplicate Merge

**Files:**
- Modify: `app/finance/store.py`
- Modify: `app/finance/service.py`
- Modify: `app/api/routes_finance.py`
- Test: `tests/test_finance_transaction_queries.py`

**Interfaces:**
- Produces `GET /transactions` with account, category, payee, tag, date, text,
  cleared/reconciled and pagination filters.
- Produces `POST /transactions/bulk` with explicit `action`.
- Produces `POST /transactions/merge` with survivor ID and duplicate IDs.

- [ ] **Step 1: Write failing query and merge tests**

```python
def test_filter_matches_payee_note_or_tag(client):
    result = client.get("/api/v1/finance/transactions?query=午饭").json()
    assert [item["id"] for item in result["items"]] == ["transaction-2"]


def test_merge_preserves_survivor_and_deletes_duplicate(client):
    result = client.post("/api/v1/finance/transactions/merge", json={
        "survivor_id": "transaction-1", "duplicate_ids": ["transaction-2"]
    }).json()
    assert result["merged"] == 1
    assert client.get("/api/v1/finance/transactions/transaction-2").status_code == 404
```

- [ ] **Step 2: Run tests and verify RED**

Run: `python -m pytest tests/test_finance_transaction_queries.py -q`  
Expected: FAIL because endpoints are missing.

- [ ] **Step 3: Implement dynamic query builder with parameterized SQL**

Never concatenate filter values into SQL.

- [ ] **Step 4: Run tests and verify GREEN**

Run: `python -m pytest tests/test_finance_transaction_queries.py -q`  
Expected: all tests pass.

### Task 9: Rules Engine and Schedules

**Files:**
- Create: `app/finance/rules_engine.py`
- Create: `app/finance/schedule_engine.py`
- Modify: `app/finance/store.py`
- Modify: `app/finance/service.py`
- Modify: `app/api/routes_finance.py`
- Test: `tests/test_finance_automation.py`

**Interfaces:**
- Produces `evaluate_rule(rule: dict, transaction: dict) -> bool`
- Produces `apply_rule(rule: dict, transaction: dict) -> dict`
- Produces `next_occurrence(start_on: date, frequency: dict, after: date) -> date | None`
- Produces CRUD/test/apply endpoints for rules and schedules.

- [ ] **Step 1: Write failing automation tests**

```python
def test_rule_all_conditions_are_required():
    rule = {"match": "all", "conditions": [
        {"field": "payee", "op": "contains", "value": "咖啡"},
        {"field": "amount", "op": "greater_than", "value": 3000},
    ]}
    assert evaluate_rule(rule, {"payee": "校园咖啡", "amount_minor": 3500})
    assert not evaluate_rule(rule, {"payee": "校园咖啡", "amount_minor": 2500})


def test_monthly_schedule_uses_next_valid_month_day():
    assert next_occurrence(date(2026, 1, 31), {"unit": "month", "interval": 1}, date(2026, 2, 1)) == date(2026, 2, 28)
```

- [ ] **Step 2: Run tests and verify RED**

Run: `python -m pytest tests/test_finance_automation.py -q`  
Expected: FAIL because modules are missing.

- [ ] **Step 3: Implement deterministic rules and date-only schedule logic**

Actions are ordered; a later action overwrites the same field. Invalid rules
are rejected before persistence.

- [ ] **Step 4: Run tests and verify GREEN**

Run: `python -m pytest tests/test_finance_automation.py -q`  
Expected: all tests pass.

### Task 10: CSV, OFX, QFX and QIF Import

**Files:**
- Create: `app/finance/importers/__init__.py`
- Create: `app/finance/importers/csv_import.py`
- Create: `app/finance/importers/ofx_import.py`
- Create: `app/finance/importers/qif_import.py`
- Modify: `app/finance/service.py`
- Modify: `app/api/routes_finance.py`
- Test: `tests/test_finance_importers.py`
- Test: `tests/test_finance_import_api.py`

**Interfaces:**
- Produces `parse_csv_transactions(content: bytes, mapping: CsvMapping) -> list[ParsedTransaction]`
- Produces `parse_ofx_transactions(content: bytes) -> list[ParsedTransaction]`
- Produces `parse_qif_transactions(content: bytes) -> list[ParsedTransaction]`
- Produces preview/commit import endpoints with duplicate summaries.

- [ ] **Step 1: Write failing importer tests with literal fixtures**

```python
def test_csv_import_handles_chinese_headers_and_negative_expense():
    rows = parse_csv_transactions(
        "日期,金额,摘要\n2026-12-05,-28.50,午饭\n".encode("utf-8"),
        CsvMapping(date="日期", amount="金额", payee="摘要"),
    )
    assert rows[0].occurred_on == "2026-12-05"
    assert rows[0].amount_minor == -2850


def test_utf16_bom_is_detected():
    content = "\ufeff日期,金额\n2026-12-05,12.00\n".encode("utf-16")
    assert parse_csv_transactions(content, CsvMapping(date="日期", amount="金额")).__len__() == 1
```

- [ ] **Step 2: Run tests and verify RED**

Run: `python -m pytest tests/test_finance_importers.py tests/test_finance_import_api.py -q`  
Expected: FAIL because import modules are missing.

- [ ] **Step 3: Implement format detection, bounded parsing and preview**

Do not write any transaction until the user submits the preview mapping.

- [ ] **Step 4: Run tests and verify GREEN**

Run: `python -m pytest tests/test_finance_importers.py tests/test_finance_import_api.py -q`  
Expected: all tests pass.

### Task 11: Backup, Restore and CSV Export

**Files:**
- Create: `app/finance/backup.py`
- Modify: `app/finance/service.py`
- Modify: `app/api/routes_finance.py`
- Test: `tests/test_finance_backup.py`

- [ ] **Step 1: Write failing round-trip and CSV injection tests**

```python
def test_backup_restore_round_trip_preserves_split_tags_and_budget(tmp_path):
    backup = create_finance_backup(finance_fixture(tmp_path), "student-a")
    restored = restore_finance_backup(new_finance_fixture(tmp_path), "student-a", backup)
    assert restored["transactions"] == 2
    assert restored["splits"] == 2


def test_csv_export_neutralizes_formula_prefix():
    output = finance_csv([{"payee": "=HYPERLINK(\"x\")"}])
    assert "'=HYPERLINK" in output
```

- [ ] **Step 2: Run tests and verify RED**

Run: `python -m pytest tests/test_finance_backup.py -q`  
Expected: FAIL because backup module is missing.

- [ ] **Step 3: Implement versioned JSON backup and safe CSV output**

Restore is transactional and validates schema version before writing.

- [ ] **Step 4: Run tests and verify GREEN**

Run: `python -m pytest tests/test_finance_backup.py -q`  
Expected: all tests pass.

### Task 12: Reports Engine and API

**Files:**
- Create: `app/finance/reports.py`
- Modify: `app/finance/service.py`
- Modify: `app/api/routes_finance.py`
- Test: `tests/test_finance_reports.py`

**Interfaces:**
- Produces `report_net_worth(transactions, accounts, end_on) -> list[TimePoint]`
- Produces `report_cash_flow(transactions, start_on, end_on, interval) -> list[CashFlowPoint]`
- Produces `report_spending(transactions, filters, group_by) -> list[BreakdownRow]`
- Produces saved report CRUD under `/reports`.

- [ ] **Step 1: Write failing report tests with hand-checked values**

```python
def test_cash_flow_excludes_transfers():
    points = report_cash_flow(fixture_transactions_with_transfer(), date(2026, 12, 1), date(2026, 12, 31), "month")
    assert points[0].income_minor == 100000
    assert points[0].expense_minor == 2850


def test_spending_groups_by_category_group():
    rows = report_spending(fixture_transactions(), {}, "category_group")
    assert rows == [BreakdownRow(key="日常", amount_minor=2850)]
```

- [ ] **Step 2: Run tests and verify RED**

Run: `python -m pytest tests/test_finance_reports.py -q`  
Expected: FAIL because reports module is missing.

- [ ] **Step 3: Implement report primitives and saved report persistence**

Default report presets call these primitives; experimental reports call the
same transaction query and report only real data.

- [ ] **Step 4: Run tests and verify GREEN**

Run: `python -m pytest tests/test_finance_reports.py -q`  
Expected: all tests pass.

### Task 13: Native Finance Workspace Shell and Overview

**Files:**
- Create: `static/features/life/finance/index.js`
- Create: `static/features/life/finance/api.js`
- Create: `static/features/life/finance/state.js`
- Create: `static/features/life/finance/finance.css`
- Create: `static/features/life/finance/views/overview.js`
- Modify: `static/life.js`
- Modify: `static/index.html`
- Test: `tests/test_finance_ui_static.py`
- Test: `tests/browser_finance_overview.py`

**Interfaces:**
- Produces `window.StudyForgeFinance.render()`, `.mount()`, `.unmount()`, `.reload()`.
- Consumes `/api/v1/finance/overview`.

- [ ] **Step 1: Write failing static and browser tests**

```python
def test_life_finance_mounts_native_module():
    html = Path("static/index.html").read_text("utf-8")
    assert "features/life/finance/index.js" in html
```

```python
page.locator('#life-nav [data-life-section="finance"]').click()
expect(page.locator("#finance-root")).to_contain_text("记账")
expect(page.locator("#finance-root")).to_contain_text("本月可分配")
```

- [ ] **Step 2: Run tests and verify RED**

Run: `python -m pytest tests/test_finance_ui_static.py -q`  
Expected: FAIL because the module and script tag are missing.

- [ ] **Step 3: Implement shell, overview, loading/error/empty states and mobile layout**

Keep `life.js` as parent navigation; finance rendering is delegated.

- [ ] **Step 4: Run tests and verify GREEN**

Run: `python -m pytest tests/test_finance_ui_static.py -q`  
Run: `python tests/browser_finance_overview.py`  
Expected: both pass with no console errors.

### Task 14: Budget Workspace

**Files:**
- Create: `static/features/life/finance/views/budget.js`
- Modify: `static/features/life/finance/finance.css`
- Modify: `static/features/life/finance/index.js`
- Test: `tests/browser_finance_budget.py`

- [ ] **Step 1: Write failing browser budget test**

```python
page.locator('[data-finance-view="budget"]').click()
page.locator('[data-budget-category="food"] [data-budget-cell]').fill("500")
page.keyboard.press("Enter")
expect(page.locator(".finance-to-budget")).to_contain_text("-500.00")
```

- [ ] **Step 2: Run test and verify RED**

Run: `python tests/browser_finance_budget.py`  
Expected: FAIL because budget view is missing.

- [ ] **Step 3: Implement month grid, direct cell edit, rollover and copy controls**

- [ ] **Step 4: Run test and verify GREEN**

Run: `python tests/browser_finance_budget.py`  
Expected: pass.

### Task 15: Account and Transaction Workspace

**Files:**
- Create: `static/features/life/finance/views/accounts.js`
- Create: `static/features/life/finance/views/transactions.js`
- Create: `static/features/life/finance/components/transaction-editor.js`
- Modify: `static/features/life/finance/finance.css`
- Modify: `static/features/life/finance/index.js`
- Test: `tests/browser_finance_transactions.py`

- [ ] **Step 1: Write failing browser test for manual entry, split, transfer and reconcile**

```python
page.locator('[data-finance-action="new-transaction"]').click()
page.locator('[name="payee"]').fill("食堂")
page.locator('[name="amount"]').fill("-28.50")
page.locator('[data-transaction-save]').click()
expect(page.locator(".finance-transaction-list")).to_contain_text("食堂")
```

- [ ] **Step 2: Run test and verify RED**

Run: `python tests/browser_finance_transactions.py`  
Expected: FAIL because views and editor are missing.

- [ ] **Step 3: Implement account tree, register, filters, inspector and mobile editor**

- [ ] **Step 4: Run test and verify GREEN**

Run: `python tests/browser_finance_transactions.py`  
Expected: pass.

### Task 16: Automation, Reports and Tools Workspace

**Files:**
- Create: `static/features/life/finance/views/automation.js`
- Create: `static/features/life/finance/views/reports.js`
- Create: `static/features/life/finance/views/tools.js`
- Create: `static/features/life/finance/components/import-wizard.js`
- Create: `static/features/life/finance/components/charts.js`
- Modify: `static/features/life/finance/index.js`
- Test: `tests/browser_finance_tools.py`

- [ ] **Step 1: Write failing browser tests for rule creation, schedule preview, report rendering and import preview**

- [ ] **Step 2: Run test and verify RED**

Run: `python tests/browser_finance_tools.py`  
Expected: fail on missing views.

- [ ] **Step 3: Implement all three views and wire to Task 8–12 APIs**

- [ ] **Step 4: Run test and verify GREEN**

Run: `python tests/browser_finance_tools.py`  
Expected: pass.

### Task 17: Bank Provider Adapters and Credentials

**Files:**
- Create: `app/finance/bank_sync/base.py`
- Create: `app/finance/bank_sync/enable_banking.py`
- Create: `app/finance/bank_sync/gocardless.py`
- Create: `app/finance/bank_sync/simplefin.py`
- Create: `app/finance/bank_sync/akahu.py`
- Create: `app/finance/bank_sync/pluggy.py`
- Create: `tests/fixtures/finance/bank_sync/`
- Modify: `app/finance/service.py`
- Modify: `app/api/routes_finance.py`
- Test: `tests/test_finance_bank_sync.py`

- [ ] **Step 1: Write failing provider contract tests with complete fixtures**

```python
def test_simplefin_normalizes_negative_amount_and_imported_id(fixture_server):
    rows = provider("simplefin").normalize(load_fixture("simplefin.json"))
    assert rows[0].amount_minor == -2850
    assert rows[0].external_id == "simplefin-1"


def test_unconfigured_provider_never_reports_success(client):
    result = client.post("/api/v1/finance/bank-sync/gocardless/sync").json()
    assert result["status"] == "not_configured"
```

- [ ] **Step 2: Run tests and verify RED**

Run: `python -m pytest tests/test_finance_bank_sync.py -q`  
Expected: FAIL because provider modules are missing.

- [ ] **Step 3: Implement provider interface, fixture parsing and credential redaction**

No live network calls in tests. Credentials are encrypted through the existing
security service and never returned in full.

- [ ] **Step 4: Run tests and verify GREEN**

Run: `python -m pytest tests/test_finance_bank_sync.py -q`  
Expected: all tests pass.

### Task 18: Structured Sync Integration

**Files:**
- Modify: `app/finance/service.py`
- Modify: `app/finance/store.py`
- Modify: `app/auth/cloud_service.py`
- Test: `tests/test_finance_sync.py`

- [ ] **Step 1: Write failing aggregate/idempotency/conflict tests**

```python
def test_transaction_payload_contains_splits_tags_and_transfer_peer():
    payload = finance_sync_payload(transaction_fixture())
    assert payload["entity_type"] == "finance.transaction"
    assert payload["payload"]["splits"]
    assert payload["payload"]["transfer_peer_id"]


def test_divergent_revision_opens_conflict_without_overwrite():
    result = sync_finance_revision(local_revision=3, remote_revision=3, payloads_differ=True)
    assert result["status"] == "conflict"
```

- [ ] **Step 2: Run tests and verify RED**

Run: `python -m pytest tests/test_finance_sync.py -q`  
Expected: FAIL because finance sync adapter is missing.

- [ ] **Step 3: Implement aggregate serialization, idempotency and conflict persistence**

- [ ] **Step 4: Run tests and verify GREEN**

Run: `python -m pytest tests/test_finance_sync.py -q`  
Expected: all tests pass.

### Task 19: Full Regression and Feature Matrix Audit

**Files:**
- Create: `docs/testing/FINANCE_PORT_FEATURE_MATRIX.md`
- Modify: `README.md`
- Modify: `docs/USER_GUIDE.md`
- Modify: `tests/browser_life_workspace.py`
- Test: all finance tests and existing life suite

- [ ] **Step 1: Map every spec feature to an endpoint, UI route and test**

Any unmapped row is implemented or explicitly tied to a failed external
provider credential requirement; stable Actual features cannot remain
unmapped.

- [ ] **Step 2: Run all finance backend tests**

Run: `python -m pytest tests/test_finance_*.py -q`  
Expected: all pass.

- [ ] **Step 3: Run existing life and account regressions**

Run: `python -m pytest tests/test_life_service.py tests/test_life_habits_api.py tests/test_life_habit_engine.py tests/test_static_shell.py tests/test_office_fusion.py -q`  
Expected: all pass.

- [ ] **Step 4: Run JavaScript syntax checks**

Run: `node --check static/life.js`  
Run: `node --check static/features/life/finance/index.js`  
Expected: exit code 0 for both.

- [ ] **Step 5: Run browser acceptance**

Run: `python tests/browser_life_workspace.py`  
Run: `python tests/browser_finance_overview.py`  
Run: `python tests/browser_finance_budget.py`  
Run: `python tests/browser_finance_transactions.py`  
Run: `python tests/browser_finance_tools.py`  
Expected: pass without console or HTTP errors.

- [ ] **Step 6: Run the full project suite**

Run: `python -m pytest -q`  
Expected: pass; any pre-existing failure is reported by name rather than hidden.
