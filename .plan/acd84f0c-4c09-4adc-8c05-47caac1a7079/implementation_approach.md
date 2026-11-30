# Implementation Approach

**Recommended approach:** build everything inside the existing Frappe app, using hooks and files that already exist. Add no new services, dependencies or doctypes.

### Backend (crm/)
1. **Fields on CRM Task** (`crm_task.json`) — add `remind_me` and a hidden `reminder_sent_at`. **FCRM Settings** gets `enable_task_reminders` and `default_task_reminder`. **CRM Notification.type** gets a new option, `Reminder`.
2. **Task logic in `crm_task.py`**
   - `CRMTask.validate()`:
     - On a new task that has a due date and no `remind_me` value, copy in the default from FCRM Settings.
     - On an existing task where `due_date` or `remind_me` changed, clear `reminder_sent_at`.
   - Shared helpers, so the job, the API and the tests all use one definition:
     - `REMINDER_OFFSETS` maps each option to a time offset.
     - `get_reminder_time(due, option)`
     - `get_overdue_conditions(user=None)`
3. **Scheduler job** — add `send_task_reminders()` in `crm_task.py` and register it in `crm/hooks.py` under the existing cron key `"*/5 * * * *"` (next to the lead-sync job).
   - If `enable_task_reminders` is off, it returns immediately.
   - The query selects tasks that have a reminder option other than None and a due date, are not Done or Canceled, have an assignee and have an empty `reminder_sent_at`. It uses one `OR` clause per option, in the form `due_date <= now + offset`.
   - For each task, in a single transaction, it inserts a `CRM Notification` (type Reminder, to the assignee, linked to the task and its lead or deal) and sets `reminder_sent_at` with `frappe.db.set_value(..., update_modified=False)`. Then it commits.
   - Because `reminder_sent_at` is checked before inserting, each reminder fires exactly once, even when the job is re-run.
   - It does not reuse `notify_user()`, because that function skips notifications when the owner and the assignee are the same person, and reminders must still go out in that case.
4. **Notifications API** (`crm/api/notifications.py`)
   - `get_hash`: Reminder returns `#tasks`.
   - When a reminder's task has no lead or deal, return `route_name: "Tasks"` so the click opens the task on the Tasks page.
5. **Dashboard** (`crm/api/dashboard.py`) — add `get_overdue_tasks(from_date, to_date, user)`. It returns the same shape as the other number cards, plus a `route` field. It counts tasks that are overdue right now, so the date range does not apply. It filters on `assigned_to = user`, and `get_dashboard` already forces `user` to the session user for Sales Users. `create_default_manager_dashboard` gets an `overdue_tasks` number card in the current spacer slot (x 8, y 2, w 4), and the spacer shrinks to x 12, w 8.
6. **Overdue list filter** — in `crm/api/doc.py:get_data`, add one guarded branch for `doctype == "CRM Task"` when `default_filters` contains `overdue`:
   - Remove the `overdue` flag and set `due_date < now`.
   - Narrow any status filter the user already has to exclude Done and Canceled (the logic is a pure helper `apply_overdue_filter(filters)` in `crm_task.py`).
   - For a Sales User who is not a manager, force `assigned_to` to the session user.
   - This works in the list and kanban views and combines with the existing filters. When the flag is absent, the code path does not change.
7. **Patch** `crm/patches/v1_0/add_task_reminders.py` (in the `post_model_sync` section of `patches.txt`):
   - Set the two settings defaults, because default values on a single doctype are not applied to existing sites.
   - Add `remind_me` after `due_date` in the existing "CRM Task-Quick Entry" layout if it is missing.
   - Add the `overdue_tasks` card to the existing "Manager Dashboard" layout if it is missing.
   - Existing task rows are not changed. Their `remind_me` stays empty, so old tasks never trigger a flood of reminders.
   - Also update `install.py` so new sites get the updated quick-entry layout.

### Frontend (frontend/src)
- `utils/overdue.js` (new, pure functions): `isOverdue(task, now)`, `getOverdueDuration(due, now)` and `formatOverdueLabel(due, now)`, which returns labels like "Overdue 2d", "Overdue 3h" or "Overdue 15m".
- `components/OverdueBadge.vue` (new, small): a frappe-ui `Badge` with `theme="red"` and a tooltip showing the exact due time.
- `pages/Tasks.vue`:
  - An "Overdue" toggle button in a quick-filter row, stored in the route query as `?overdue=1`. It passes `{ overdue: 1 }` through the existing ViewControls `filters` prop (default_filters), and an `assigned_to` query parameter from the Dashboard is applied as a normal filter.
  - The badge appears in the kanban card actions slot and in the list view through `TasksListView.vue` on the `due_date` cell.
- `components/Activities/TaskArea.vue`: the badge appears next to the due date on the Lead and Deal Tasks tab.
- `components/Notifications.vue`: Reminder items show a clock icon instead of the sender's avatar, and `getRoute` handles `route_name === 'Tasks'` by going to `{name:'Tasks', query:{open: task}}`. Tasks.vue already supports the `open` parameter.
- `components/Dashboard/DashboardItem.vue`: when a number card's `item.data.route` is set and the dashboard is not being edited, clicking the card calls `router.push(route)`. Cards without a route behave as before.
- `components/Settings/GeneralSettings.vue`: an "Enable task reminders" `Switch` and a "Default reminder" `FormControl` select, following the existing rows.

### Tests
- **Backend** — `test_crm_task.py`, with new cases for:
  - the reminder time for each option
  - no duplicate reminders across two job runs
  - reset when the due date or reminder changes
  - Done and Canceled tasks being skipped
  - the settings toggle
  - the default reminder being applied
  - the `apply_overdue_filter` merge
- **Backend** — `crm/tests/test_dashboard_overdue.py`: the overdue count, and the user and role scoping.
- **Frontend unit** — `frontend/tests/unit/overdue.test.js`.
- **End-to-end** — `e2e/pages/tasks.page.ts` and `e2e/pages/dashboard.page.ts` (page objects), plus `e2e/tests/task-reminders.spec.ts`. Test data is set up through the existing `e2e/helpers/frappe.ts` REST helpers, for example creating a task whose due date is in the past.

**Rationale:** each change goes into a pattern the codebase already has: the scheduler cron key, CRM Notification, `GeneralSettings` switches, the `get_<name>` lookup for dashboard cards, the ViewControls `default_filters` prop and `patches.txt`. Every new behaviour only runs when a new flag or field is present, which keeps the constraint against changing existing behaviour.
