# Validation

**Recommended business rules and edge cases**

### Reminder timing
- `reminder_time = due_date - offset`. The offsets are 0, 15m, 1h and 1d. `None` or blank means there is no reminder time.
- The job sends a reminder when all of these hold:
  - reminders are enabled in settings
  - `reminder_time <= now`
  - `status not in (Done, Canceled)`
  - `assigned_to` is set
  - `reminder_sent_at IS NULL`
- **Catch-up:** if the reminder time is already past when a task is saved (for example, "1 day before" on a task due in 2 hours), the reminder fires on the next 5-minute run rather than being skipped. Tasks that are already overdue still get their one reminder. This beats a silent miss, and it only applies to tasks that have a reminder set.
- All times use the system time zone (`frappe.utils.now_datetime()`), the same as the existing `due_date` handling.

### Defaults
- The settings default applies **only on insert**, and only when `due_date` is set and `remind_me` is blank.
- An explicit `None` is respected.
- A task with no due date keeps `remind_me` blank.

### Reset
- On update, if `due_date` or `remind_me` changed, set `reminder_sent_at = None`.
- Reassigning a task or changing its status does not reset the reminder, so moving a task back from Done does not send a second reminder for the same due time.

### Settings toggle
- When `enable_task_reminders = 0`, the job sends nothing and does not mark tasks.
- When the toggle is switched back on, tasks whose reminder time has passed and that were never reminded will fire on the next run. This is intended, and it is documented in the settings description.

### Overdue
- A task is overdue when `due_date < now` and `status not in (Done, Canceled)`.
- Tasks without a `due_date` are never overdue.
- The backend `get_overdue_conditions` and the frontend `isOverdue` use the same definition, and both are tested.

### Overdue label
- The duration is rounded down to the largest unit: under 1h shows "Overdue Nm", under 24h shows "Overdue Nh", otherwise "Overdue Nd".
- The minimum is "Overdue 1m".
- The tooltip shows the full due date and time.

### Role scoping (AC 9)
- This is done **without changing CRM Task permissions**, because the locked Security constraint says no changes. Only the new surfaces are scoped:
  - Reminders only ever go to `assigned_to`. CRM Notification already has a `to_user` permission query.
  - The overdue dashboard count: `get_dashboard` and `get_chart` already force `user = session user` for Sales Users who are not managers.
  - The Overdue quick filter: the backend forces `assigned_to = session user` for Sales Users in the `overdue` branch.
- Sales Managers and System Managers see everyone's overdue tasks, optionally narrowed by the Dashboard user filter.
- Existing task visibility in the normal Tasks list is left as it is today.

### Filter combination
- The Overdue filter is combined with AND alongside the user's filters.
- If the user already has a `status` filter, it is narrowed to exclude Done and Canceled.
- If the user already has a `due_date` filter, the overdue condition `due_date < now` replaces it while the toggle is on. This is shown in the UI, because the toggle replaces that filter chip.

### Errors and robustness
- The job processes each task in its own try/except. On failure it calls `frappe.log_error(title="Task reminder failed")`, rolls back that task and continues.
- If the assignee user is disabled, that task is skipped and `reminder_sent_at` is set, so it does not retry forever.
- If the linked lead or deal was deleted, the notification is still sent and routes to the Tasks page.

### Notification content
- `notification_text` is built server-side with escaped title and due time, using `frappe.utils.escape_html` and `format_datetime`. The frontend already applies `sanitizeHTML`.

### Testing
- Backend: freeze time with `frappe.tests.utils.change_settings` and `freeze_time` (both already used in Frappe tests) to cover every option at its boundary, the timestamps just before and just after.
- Existing suites must stay green, with no edits to existing tests other than the default-dashboard layout assertion, if one exists.
