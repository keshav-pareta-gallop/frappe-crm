# Implementation Approach

**Recommended: build on the hooks and components that already exist. No new endpoints or services.**

**Backend (`crm/`)**
- **Reminder job:** `crm/fcrm/doctype/crm_task/crm_task.py::send_task_reminders`, registered in `hooks.py` under `scheduler_events["cron"]["*/5 * * * *"]` next to the lead-sync job.
  - If `enable_task_reminders` is off, it returns immediately.
  - Candidate query: `status not in (Done, Canceled)`, `assigned_to` set, `reminder_sent_at` null, `remind_before` not in ("", "None"), `due_date <= now + 1 day` (1 day is the largest offset).
  - Python then keeps tasks where `due_date - offset <= now_datetime()`.
  - For each match, insert one `CRM Notification` directly (not through `notify_user`, because that skips self-assigned tasks):
    - `type="Reminder"`, `to_user=assigned_to`, `from_user=owner`
    - `notification_type_doctype="CRM Task"`, `notification_type_doc=task.name`
    - `reference_doctype/name` = the task's lead or deal
    - `notification_text` = the task title plus the formatted due time
  - Then `frappe.db.set_value(..., "reminder_sent_at", now, update_modified=False)` so `modified` and the validate hooks are untouched. Commit per task, so one failure doesn't block the rest.
  - The offset map is a module constant `REMINDER_OFFSETS`, reused by the tests.
- **Task controller (`CRMTask`):**
  - New `before_insert`: if `due_date` is set and in the future, and `remind_before` is blank, apply `default_task_reminder`.
  - `validate`: if `due_date`, `remind_before` or `assigned_to` changed, clear `reminder_sent_at`. This runs before the existing early `return`, and the current assignment logic stays as is.
- **Notifications API:** `crm/api/notifications.py::get_hash` returns `#tasks` for `Reminder`. `get_notifications` adds `task_name` so the frontend can route tasks that have no lead or deal.
- **Dashboard:** `get_overdue_tasks(from_date, to_date, user)` in `crm/api/dashboard.py`. `get_dashboard`/`get_chart` find it through the existing `get_{name}` lookup.
  - It's a count right now: `due_date < now` and status not Done/Canceled, plus `assigned_to == user` when a user is set. The date range is deliberately ignored, because "overdue" is a current state.
  - Returns `{title: "Overdue tasks", tooltip, value}`.
  - Sales-user scoping comes from the existing `is_sales_user → user = session.user` in `get_dashboard`.

**Frontend (`frontend/src`)**
- **New pure module `utils/overdue.js`:**
  - `isOverdue(task, now)` and `formatOverdue(dueDate, now)`, which returns "2h", "3d" or "45m" using dayjs, the same as `formatDate`.
  - `buildOverdueFilters(currentFilters, { now, user, isManager })` returns `default_filters` that **intersect** with whatever the user already filtered:
    - status: the user's statuses minus Done/Canceled, otherwise `not in [Done, Canceled]`.
    - due_date: `< now`, or the user's range clamped to now.
    - assigned_to: forced to the current user for non-manager Sales Users.
- **`Tasks.vue`:** an "Overdue" toggle (frappe-ui `Button`) in the header. When on, `buildOverdueFilters(...)` is passed through the existing `filters` prop of `ViewControls`, which `crm.api.doc.get_data` already merges as `default_filters`. Nothing changes in `get_data`. The toggle is driven by `route.query.overdue=1` (and an optional `assigned_to`), so the dashboard can deep-link to it.
- **Indicators:**
  - `TasksListView.vue`: the `due_date` cell.
  - `Tasks.vue` kanban: the `#fields`/`#actions` slot. Check that `due_date` and `status` are in the kanban row payload, and add them to the fetched rows if not.
  - `Activities/TaskArea.vue`: Lead/Deal Tasks tab.
- **Dashboard click-through:** in `DashboardItem.vue`, clicking the `number_chart` whose `item.name === 'overdue_tasks'` (and only while not editing) does `router.push({name:'Tasks', params:{viewType:'list'}, query:{overdue:1, assigned_to: filters.user}})`. `filters` comes from the existing `provide('filters')`. Add `overdue_tasks` to `AddChartModal`'s list of number charts.
- **Notifications panel:** in `Notifications.vue`, a `Reminder` row shows a bell/clock icon instead of the avatar. `getRoute` sends it to the Lead/Deal with `#tasks`, or to `Tasks?open=<task>` when the task has no lead or deal. The existing `markAsRead(notification_type_doc)` is reused.
- **Settings:** two rows in `Settings/GeneralSettings.vue`: a `Switch` and a `Select`, using the existing row pattern.

**Why this approach:** each piece extends a pattern that's already in place (cron hook, `get_{name}` dashboard dispatch, the `default_filters` channel, the `CRM Notification` panel). So there are no new endpoints, no dependencies, and no change to how existing tasks or lists behave (locked constraints).
