# Data Mapping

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
