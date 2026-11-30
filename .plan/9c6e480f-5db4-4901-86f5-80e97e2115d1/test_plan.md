# Test Plan

**Recommended: extend the existing test suites in place (AC11–14).**

**Backend (Frappe `IntegrationTestCase`, `bench run-tests --app crm`)**
- `crm/fcrm/doctype/crm_task/test_crm_task.py`. Time is frozen with `frappe.tests.utils` / `freeze_time`.
  - Reminder timing for each of the 4 offsets: nothing sent just before the reminder time, sent just after.
  - `None` and blank: never sent.
  - No duplicates: running the job twice gives 1 notification.
  - Changing the due date resets `reminder_sent_at` and fires again once. Same for changing `remind_before`.
  - Done and Canceled tasks are excluded. Tasks with no assignee are skipped.
  - Settings toggle off: nothing is sent.
  - The default reminder is applied on insert when blank. An explicit `None` is kept. A past due date gets no default.
  - The notification has the right type, to_user and reference.
- `crm/api/test_dashboard.py` (new or extended): `get_overdue_tasks` counts correctly, ignores Done/Canceled and future tasks, and respects the user filter. Through `get_dashboard`, a Sales User sees only their own count, whatever `user` is passed. A Sales Manager sees all tasks, or the chosen user's.
- A patch test: running `add_task_reminders` twice leaves exactly one `overdue_tasks` dashboard item, and existing task rows are unchanged.

**Frontend unit (Vitest, `frontend/tests/unit/overdue.test.js`)**
- `isOverdue`: past, future, no due date, Done, Canceled.
- `formatOverdue`: the minute, hour and day boundaries, and flooring.
- `buildOverdueFilters`: no existing filters; intersecting a user status filter (including Done giving an empty result); clamping a due_date range; forcing `assigned_to` for non-managers.

**E2E (Playwright, page-object pattern)**
- New page objects, exported from `e2e/pages/index.ts`:
  - `e2e/pages/tasks.page.ts`: goto, openCreateModal, createTask({title, dueDate, remindBefore}), toggleOverdue, row(text), overdueBadge(row).
  - `e2e/pages/dashboard.page.ts`: goto, card('Overdue tasks'), clickCard.
- New spec `e2e/tests/task-reminders.spec.ts`:
  1. Create a task with "1 hour before" through the modal, then check the value through `getList`.
  2. Seed an overdue task and a future task through the API helper. Check the "Overdue" badge, then the quick filter shows only the overdue one.
  3. Dashboard "Overdue tasks" card: the count is at least 1, and clicking it lands on `/crm/tasks/list?overdue=1` with the toggle on.
- `cleanupE2ERecords` is extended to delete E2E `CRM Task` rows.

**Regression:** all existing pytest, Vitest and Playwright suites must stay green. The `create_default_manager_dashboard` and `reset_to_default` behaviour is only extended, so existing dashboard tests are checked against the new layout length.
