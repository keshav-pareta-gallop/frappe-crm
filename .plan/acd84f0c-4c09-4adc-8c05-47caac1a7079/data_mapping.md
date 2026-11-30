# Data Mapping

**Recommended:** add fields only, with no new tables. Every change extends an existing doctype through its JSON definition, which `bench migrate` syncs, and one post-model-sync patch backfills settings and layouts.

```mermaid
erDiagram
    CRM_TASK {
        bigint name PK "autoincrement, existing"
        varchar title "existing"
        varchar status "existing: Backlog Todo In Progress Done Canceled"
        datetime due_date "existing"
        varchar assigned_to FK "existing, Link User"
        varchar reference_doctype "existing"
        varchar reference_docname "existing"
        varchar remind_me "NEW Select, blank None At due time 15 minutes before 1 hour before 1 day before"
        datetime reminder_sent_at "NEW hidden, read_only, no_copy"
    }
    CRM_NOTIFICATION {
        varchar name PK "existing"
        varchar type "existing Select, NEW option Reminder"
        varchar to_user FK "existing"
        varchar from_user FK "existing"
        varchar notification_type_doctype "CRM Task for Reminder"
        varchar notification_type_doc "task name"
        varchar reference_doctype "CRM Lead or CRM Deal"
        varchar reference_name "lead or deal id"
        text notification_text "existing"
        int read "existing"
    }
    FCRM_SETTINGS {
        int enable_task_reminders "NEW Check default 1"
        varchar default_task_reminder "NEW Select default 1 hour before"
    }
    CRM_DASHBOARD {
        varchar name PK "Manager Dashboard"
        longtext layout "JSON, NEW item overdue_tasks"
    }
    USER {
        varchar name PK
    }
    USER ||--o{ CRM_TASK : "assigned_to"
    CRM_TASK ||--o{ CRM_NOTIFICATION : "notification_type_doc"
    USER ||--o{ CRM_NOTIFICATION : "to_user"
```

### Field changes
| Doctype / table | Field | Type | Details | Existing data |
|---|---|---|---|---|
| CRM Task (`tabCRM Task`) | `remind_me` (label "Remind me") | Select | Options are blank, `None`, `At due time`, `15 minutes before`, `1 hour before` and `1 day before`. It is placed after `due_date` in `field_order`. A blank value means "not chosen", so the settings default applies on insert. `None` means the user opted out. | Stays NULL, so existing tasks get no reminders |
| CRM Task | `reminder_sent_at` | Datetime | `hidden`, `read_only`, `no_copy`. It is the only guard against sending a reminder twice. | Stays NULL |
| CRM Notification | `type` | Select (existing) | Adds `Reminder` to `Mention, Task, Assignment, WhatsApp`. The column is varchar, so no data is migrated. | No change |
| FCRM Settings (single doctype) | `enable_task_reminders` | Check | default 1, in the Settings tab after `auto_reopen_on_new_communication` | The patch sets it to 1 |
| FCRM Settings | `default_task_reminder` | Select | Same options as `remind_me` without the blank one. Default is `1 hour before`. `depends_on: enable_task_reminders` | The patch sets it to `1 hour before` |
| CRM Fields Layout "CRM Task-Quick Entry" | layout JSON | — | `remind_me` is added under `due_date` in `column_9XjK` | The patch adds it only if missing |
| CRM Dashboard "Manager Dashboard" | layout JSON | — | Adds `{"name":"overdue_tasks","type":"number_chart","tooltip":"Tasks past their due date that are not done or canceled","layout":{"x":8,"y":2,"w":4,"h":3,"i":"overdue_tasks"}}`. The spacer becomes `x 12, w 8`. | The patch appends the card only if it is missing. On a customised layout, the spacer is not moved and the card goes into the first free row. |

### Index
- Add `search_index: 1` on `CRM Task.due_date`. Both the scheduler query and the overdue count filter on it.
- This is a non-destructive DDL change, applied by migrate.

### Patch
`crm/patches/v1_0/add_task_reminders.py`, listed under `[post_model_sync]` in `crm/patches.txt`.
- It is idempotent and does not change any rows in `tabCRM Task`.

**Rationale:** the destination already has every table involved: CRM Task, CRM Notification, FCRM Settings and CRM Dashboard. Reminders are one-per-task state, so a single `reminder_sent_at` column is simpler than a separate log table and gives the "exactly once" guarantee directly. Leaving existing tasks' `remind_me` empty satisfies "without changing existing task data" and avoids a burst of reminders for historical tasks on upgrade.
