# Locked Decisions for Story 9c6e480f-5db4-4901-86f5-80e97e2115d1

## Implementation Approach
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

## Data Mapping
**Recommended: add fields to the existing doctypes, no new tables.** Everything lives in what's already there: `CRM Task`, `FCRM Settings`, `CRM Notification` and `CRM Dashboard`. Field changes go in the doctype JSON and reach the database through model sync. One post-model-sync patch backfills the settings, the layout and the dashboard.

```mermaid
erDiagram
    CRM_TASK {
        int name PK "autoincrement"
        string title
        string status "Backlog, Todo, In Progress, Done, Canceled"
        datetime due_date
        string assigned_to FK "User"
        string reference_doctype
        string reference_docname
        string remind_before "NEW select: None, At due time, 15 minutes before, 1 hour before, 1 day before"
        datetime reminder_sent_at "NEW hidden, read_only, no_copy"
    }
    CRM_NOTIFICATION {
        string name PK
        string type "Mention, Task, Assignment, WhatsApp, NEW Reminder"
        string to_user FK "User"
        string from_user FK "User"
        string notification_text
        string notification_type_doctype "CRM Task"
        string notification_type_doc "task name"
        string reference_doctype "CRM Lead or CRM Deal"
        string reference_name
        int read
    }
    FCRM_SETTINGS {
        int enable_task_reminders "NEW check, default 1"
        string default_task_reminder "NEW select, default 1 hour before"
    }
    CRM_DASHBOARD {
        string name PK "Manager Dashboard"
        string layout "JSON, NEW overdue_tasks number_chart item"
    }
    USER {
        string name PK
    }
    USER ||--o{ CRM_TASK : "assigned_to"
    CRM_TASK ||--o{ CRM_NOTIFICATION : "reminder for"
    USER ||--o{ CRM_NOTIFICATION : "to_user"
```

| Doctype / record | Change | Detail |
|---|---|---|
| `CRM Task` (`crm_task.json`) | + `remind_before` Select, label "Remind me" | Options are a blank line, then `None / At due time / 15 minutes before / 1 hour before / 1 day before`. **Blank means "not chosen"**, so the default applies. `None` means the user explicitly turned reminders off. Placed after `due_date` in `field_order` |
| `CRM Task` | + `reminder_sent_at` Datetime | `hidden: 1`, `read_only: 1`, `no_copy: 1` |
| `crm_task.py` | Regenerate the `TYPE_CHECKING` block | |
| `FCRM Settings` | + `enable_task_reminders` Check, default 1 | |
| `FCRM Settings` | + `default_task_reminder` Select, default `1 hour before` | Same options as the task field, without the blank |
| `CRM Notification` | `type` options get `Reminder` added | Literal type updated |
| `CRM Fields Layout` "CRM Task-Quick Entry" | `remind_before` inserted after `due_date` | Done in `install.py` defaults and in the patch |
| `CRM Dashboard` "Manager Dashboard" layout | + `{"name":"overdue_tasks","type":"number_chart","layout":{"x":8,"y":2,"w":4,"h":3}}` | The default spacer shrinks to x=12, w=8 |

**Patch `crm.patches.v1_0.add_task_reminders`** (in the `[post_model_sync]` section of `patches.txt`):
1. Sets the two settings defaults with `frappe.db.set_single_value`, but only where they are still null. Defaults on a Single doctype are not applied on existing sites.
2. Adds `remind_before` to the Task quick-entry layout if it's missing.
3. If `overdue_tasks` isn't in the Manager Dashboard layout yet, adds it. It goes into the untouched default spacer slot if that still exists. Otherwise it goes at the bottom (`y = max(y+h)`).
4. **Does not touch any `CRM Task` rows.** Existing tasks keep a blank `remind_before`, so they get no reminder. This avoids a burst of notifications for old tasks right after upgrade (AC10).

The patch is idempotent, so running it again is a no-op.

## UI/UX
**Recommended: small additions to existing screens, using frappe-ui components and existing Tailwind tokens only (`text-ink-gray-*`, `bg-surface-*`, `text-ink-red-*`/`bg-surface-red-*`). No new pages.**

1. **Task create/edit modal** (the existing `useDoctypeModal` + "CRM Task-Quick Entry" FieldLayout): a "Remind me" Select is rendered automatically next to Due Date once it's in the layout. No component code is needed. When nothing is picked, the placeholder reads "Default (1 hour before)".
2. **Overdue indicator:** a frappe-ui `Badge theme="red" variant="subtle"` labelled "Overdue · 2d", with a Tooltip showing the full due time. It's used in:
   - the `TasksListView.vue` due_date cell, next to the existing date, whose text also turns `text-ink-red-4`;
   - the Tasks kanban card `#fields` slot when `due_date` is shown, otherwise the `#actions` row;
   - `Activities/TaskArea.vue`, after the due date in the meta line.
3. **Tasks page "Overdue" quick filter:** a toggle `Button` in the `LayoutHeader` right side, before Create, with a clock icon. When active it uses `variant="subtle" theme="red"` and shows the count. It combines with the ViewControls filters, and the active state is kept in `?overdue=1`.
4. **Dashboard card:** "Overdue tasks", a `number_chart` in the existing `DashboardItem` NumberChart style. It sits in the empty spacer slot in row 2 and is clickable (it already has `cursor-pointer`). It opens Tasks with the Overdue filter and the selected Sales User.
5. **Notifications panel:** a Reminder row in `Notifications.vue` shows a bell icon in a gray circle (instead of the avatar), the "**Reminder:** *Follow up on proposal* is due at 3:00 PM" text, and the time ago. Clicking it opens the Lead/Deal on `#tasks`.
6. **Settings → General:** two rows in the existing `GeneralSettings.vue` pattern: "Enable task reminders" (`Switch`) and "Default reminder" (`Select`, disabled when the switch is off).

The prototype below shows all six surfaces (tabs at the top). Every toggle and filter in it works.
Artifacts: `artifacts/task_reminders___overdue___ui_prototype.html`

## Validation
**Recommended business rules and edge cases.** Reminders never block a save. They are best-effort and silent when they can't apply.

**Reminder firing**
- Reminder time = `due_date − offset`. Offsets: At due time 0, 15 minutes before 15m, 1 hour before 60m, 1 day before 1440m. A blank or `None` reminder means no reminder.
- A reminder fires only when: settings are enabled, a due date is set, an assignee is set, status is not Done/Canceled, `reminder_sent_at` is null, and the reminder time is `<= now`.
- **Exactly once:** the `reminder_sent_at` guard plus `set_value` in the same job. Frappe doesn't run the same scheduled method twice at once, so no extra locking is needed.
- **Reset:** a change to `due_date`, `remind_before` or `assigned_to` clears `reminder_sent_at`, so the reminder fires once more. Resetting on assignee change goes slightly beyond AC4, so the new assignee actually gets reminded. Status changes don't reset it.
- **Done/Canceled and then reopened:** if a reminder was already sent, it doesn't fire again. If not, it fires on the next run.
- **Settings off:** the job does nothing. When reminders are turned back on, any reminder whose time has passed fires once (literal reading of AC3).
- **Default reminder:** applied only on insert, only when `remind_before` is blank and `due_date` is in the future. This stops imports or back-dated tasks from triggering a burst of reminders. An explicit `None` is kept.
- **Times:** all comparisons use `frappe.utils.now_datetime()`, the system timezone that `due_date` is stored in.

**Overdue**
- `overdue = due_date set AND due_date < now AND status ∉ {Done, Canceled}`. The same definition is used in Python (`get_overdue_tasks`, tests) and JS (`isOverdue`).
- Duration label: under 1h shows minutes, under 24h shows hours, otherwise days, always floored (e.g. "Overdue · 3d"). No label when the task isn't overdue or has no due date.
- **Quick filter combined with other filters:** results are always the intersection. For example, Overdue plus status=Done gives an empty list, never "all overdue".

**Role scoping (AC9)** — no permission changes:
- Reminders go only to `assigned_to`. The existing `CRM Notification` permission query already limits the panel to `to_user`.
- Dashboard count: Sales Users are forced to `user = session.user`, as `get_dashboard` already does. Managers can pick any user or see everyone.
- Overdue quick filter: non-manager Sales Users always get `assigned_to = me`. Managers can see everyone, or the `assigned_to` passed from the dashboard.
- Overdue badge: for non-manager Sales Users it only shows on tasks assigned to them. This is the literal reading of AC9. Showing it on every task they can see is a one-line change if preferred.

**Error handling:** a failure on one task in the job is logged with `frappe.log_error` and that task is skipped. Its `reminder_sent_at` stays null, so it's retried on the next run.

## Test Plan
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
