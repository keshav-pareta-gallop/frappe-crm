# UI/UX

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
