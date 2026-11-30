# Validation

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
