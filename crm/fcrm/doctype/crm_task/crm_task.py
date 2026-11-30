# Copyright (c) 2023, Frappe Technologies Pvt. Ltd. and contributors
# For license information, please see license.txt

from datetime import timedelta

import frappe
from frappe import _
from frappe.desk.form.assign_to import add as assign
from frappe.desk.form.assign_to import remove as unassign
from frappe.model.document import Document
from frappe.utils import add_to_date, escape_html, format_datetime, get_datetime, now_datetime

# Minutes before the due date at which a reminder fires, per "Remind me" option.
# A blank value means "not chosen" (the settings default applies on insert) and "None" means
# reminders are explicitly off; neither is a key here, so neither ever fires.
REMINDER_OFFSETS = {
	"At due time": 0,
	"15 minutes before": 15,
	"1 hour before": 60,
	"1 day before": 1440,
}
MAX_REMINDER_OFFSET = max(REMINDER_OFFSETS.values())
CLOSED_TASK_STATUSES = ("Done", "Canceled")


class CRMTask(Document):
	# begin: auto-generated types
	# This code is auto-generated. Do not modify anything in this block.

	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		assigned_to: DF.Link | None
		description: DF.TextEditor | None
		due_date: DF.Datetime | None
		name: DF.Int | None
		priority: DF.Literal["Low", "Medium", "High"]
		reference_docname: DF.DynamicLink | None
		reference_doctype: DF.Link | None
		remind_before: DF.Literal[
			"", "None", "At due time", "15 minutes before", "1 hour before", "1 day before"
		]
		reminder_sent_at: DF.Datetime | None
		start_date: DF.Date | None
		status: DF.Literal["Backlog", "Todo", "In Progress", "Done", "Canceled"]
		title: DF.Data
	# end: auto-generated types

	def before_insert(self):
		self.apply_default_reminder()

	def after_insert(self):
		self.assign_to()

	def validate(self):
		self.reset_reminder_if_needed()

		if self.is_new() or not self.assigned_to:
			return

		if self.get_doc_before_save().assigned_to != self.assigned_to:
			self.unassign_from_previous_user(self.get_doc_before_save().assigned_to)
			self.assign_to()

	def apply_default_reminder(self):
		"""Use the settings default when no reminder was chosen and the due date is still ahead.

		An explicit "None" is kept, and past due dates (imports, back-dated tasks) get no default
		so they don't trigger a burst of reminders."""
		if self.remind_before or not self.due_date:
			return
		if get_datetime(self.due_date) <= now_datetime():
			return
		default = frappe.db.get_single_value("FCRM Settings", "default_task_reminder")
		if default:
			self.remind_before = default

	def reset_reminder_if_needed(self):
		"""Clear reminder_sent_at when the due date, reminder or assignee changes so the new
		reminder fires exactly once more."""
		if self.is_new() or not self.reminder_sent_at:
			return
		if (
			self.has_value_changed("due_date")
			or self.has_value_changed("remind_before")
			or self.has_value_changed("assigned_to")
		):
			self.reminder_sent_at = None

	def unassign_from_previous_user(self, user: str | None):
		if user:
			unassign(self.doctype, self.name, user)

	def assign_to(self):
		if self.assigned_to:
			assign(
				{
					"assign_to": [self.assigned_to],
					"doctype": self.doctype,
					"name": self.name,
					"description": self.title or self.description,
				}
			)

	@staticmethod
	def default_list_data():
		columns = [
			{
				"label": "Title",
				"type": "Data",
				"key": "title",
				"width": "16rem",
			},
			{
				"label": "Status",
				"type": "Select",
				"key": "status",
				"width": "8rem",
			},
			{
				"label": "Priority",
				"type": "Select",
				"key": "priority",
				"width": "8rem",
			},
			{
				"label": "Due Date",
				"type": "Date",
				"key": "due_date",
				"width": "8rem",
			},
			{
				"label": "Assigned To",
				"type": "Link",
				"key": "assigned_to",
				"width": "10rem",
			},
			{
				"label": "Last Modified",
				"type": "Datetime",
				"key": "modified",
				"width": "8rem",
			},
		]

		rows = [
			"name",
			"title",
			"description",
			"assigned_to",
			"due_date",
			"status",
			"priority",
			"reference_doctype",
			"reference_docname",
			"modified",
		]
		return {"columns": columns, "rows": rows}

	@staticmethod
	def default_kanban_settings():
		return {
			"column_field": "status",
			"title_field": "title",
			"kanban_fields": '["description", "priority", "creation"]',
		}


def get_reminder_time(due_date, remind_before):
	"""Return the datetime at which the reminder fires, or None when no reminder applies."""
	if not due_date or remind_before not in REMINDER_OFFSETS:
		return None
	return get_datetime(due_date) - timedelta(minutes=REMINDER_OFFSETS[remind_before])


def get_reminder_notification_text(task) -> str:
	title = escape_html(task.title or _("Untitled task"))
	due = escape_html(format_datetime(task.due_date))
	return f"""
		<div class="mb-2 leading-5 text-ink-gray-5">
			<span class="font-medium text-ink-gray-9">{_("Reminder:")}</span>
			<span class="font-medium text-ink-gray-9">{title}</span>
			<span>{_("is due at {0}").format(due)}</span>
		</div>
	"""


@frappe.whitelist()
def send_task_reminders():
	"""Scheduled every 5 minutes: create one "Reminder" CRM Notification per due reminder.

	Whitelisted for System Managers only so smoke checks can trigger a run on demand; the
	scheduler runs it as Administrator."""
	frappe.only_for("System Manager")
	if not frappe.db.get_single_value("FCRM Settings", "enable_task_reminders"):
		return

	now = now_datetime()
	tasks = frappe.get_all(
		"CRM Task",
		filters={
			"status": ["not in", list(CLOSED_TASK_STATUSES)],
			"assigned_to": ["is", "set"],
			"reminder_sent_at": ["is", "not set"],
			"remind_before": ["in", list(REMINDER_OFFSETS)],
			"due_date": ["<=", add_to_date(now, minutes=MAX_REMINDER_OFFSET)],
		},
		fields=[
			"name",
			"title",
			"owner",
			"assigned_to",
			"due_date",
			"remind_before",
			"reference_doctype",
			"reference_docname",
		],
	)

	for task in tasks:
		reminder_time = get_reminder_time(task.due_date, task.remind_before)
		if not reminder_time or reminder_time > now:
			continue
		try:
			frappe.get_doc(
				{
					"doctype": "CRM Notification",
					"type": "Reminder",
					"from_user": task.owner,
					"to_user": task.assigned_to,
					"message": task.title,
					"notification_text": get_reminder_notification_text(task),
					"notification_type_doctype": "CRM Task",
					"notification_type_doc": task.name,
					"reference_doctype": task.reference_doctype,
					"reference_name": task.reference_docname,
				}
			).insert(ignore_permissions=True)
			frappe.db.set_value("CRM Task", task.name, "reminder_sent_at", now, update_modified=False)
			frappe.db.commit()  # nosemgrep: one task's failure must not undo the others
		except Exception:
			frappe.db.rollback()
			frappe.log_error(title=_("Task reminder failed for CRM Task {0}").format(task.name))
