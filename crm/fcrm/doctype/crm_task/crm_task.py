# Copyright (c) 2023, Frappe Technologies Pvt. Ltd. and contributors
# For license information, please see license.txt

import html
import operator
import re
from datetime import datetime, timedelta
from functools import reduce

import frappe
from frappe.desk.form.assign_to import add as assign
from frappe.desk.form.assign_to import remove as unassign
from frappe.model.document import Document
from frappe.utils import cint, escape_html, format_datetime, get_datetime, now_datetime

REMINDER_OFFSETS = {
	"At due time": timedelta(0),
	"15 minutes before": timedelta(minutes=15),
	"1 hour before": timedelta(hours=1),
	"1 day before": timedelta(days=1),
}
TASK_STATUSES = ("Backlog", "Todo", "In Progress", "Done", "Canceled")
CLOSED_TASK_STATUSES = ("Done", "Canceled")
OVERDUE_FLOOR = datetime(1900, 1, 1)
REMINDER_REFERENCE_DOCTYPES = ("CRM Lead", "CRM Deal")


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
		remind_me: DF.Literal["", "None", "At due time", "15 minutes before", "1 hour before", "1 day before"]
		reminder_sent_at: DF.Datetime | None
		start_date: DF.Date | None
		status: DF.Literal["Backlog", "Todo", "In Progress", "Done", "Canceled"]
		title: DF.Data
	# end: auto-generated types

	def after_insert(self):
		self.assign_to()

	def validate(self):
		if self.is_new():
			self.set_default_reminder()
			return

		if self.reminder_inputs_changed():
			self.reminder_sent_at = None

		if not self.assigned_to:
			return

		if self.get_doc_before_save().assigned_to != self.assigned_to:
			self.unassign_from_previous_user(self.get_doc_before_save().assigned_to)
			self.assign_to()

	def set_default_reminder(self):
		"""Blank means 'not chosen', so the settings default applies; an explicit 'None' is kept."""
		if not self.due_date or self.remind_me:
			return

		settings = get_task_reminder_settings()
		if settings.enabled and settings.default_reminder:
			self.remind_me = settings.default_reminder

	def reminder_inputs_changed(self) -> bool:
		previous = self.get_doc_before_save()
		if not previous:
			return False

		previous_due = get_datetime(previous.due_date) if previous.due_date else None
		current_due = get_datetime(self.due_date) if self.due_date else None
		return previous_due != current_due or (previous.remind_me or "") != (self.remind_me or "")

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
				"width": "12rem",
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


def get_task_reminder_settings():
	# Read stored values only, so the field defaults still apply on sites where they were never saved
	settings = frappe.db.get_singles_dict("FCRM Settings")
	enabled = settings.get("enable_task_reminders")
	default_reminder = settings.get("default_task_reminder")
	return frappe._dict(
		enabled=cint(enabled) if enabled is not None else 1,
		default_reminder=default_reminder if default_reminder is not None else "1 hour before",
	)


def get_reminder_time(due, option):
	"""Return when the reminder for a task due at `due` fires, or None when it has no reminder."""
	if not due or option not in REMINDER_OFFSETS:
		return None
	return get_datetime(due) - REMINDER_OFFSETS[option]


def get_overdue_due_date_filter(now=None):
	"""`due_date < now` that also excludes tasks without a due date.

	frappe.get_list wraps `<` in ifnull(due_date, '0001-01-01'), which would make tasks without a due
	date match, so the condition is a range starting after that fallback and ending just before now.
	"""
	return ["between", [OVERDUE_FLOOR, (now or now_datetime()) - timedelta(microseconds=1)]]


def get_overdue_conditions(user=None):
	"""Filters (frappe.get_all style) matching tasks past their due date that are not Done or Canceled."""
	conditions = {
		"due_date": get_overdue_due_date_filter(),
		"status": ["not in", list(CLOSED_TASK_STATUSES)],
	}
	if user:
		conditions["assigned_to"] = user
	return conditions


def apply_overdue_filter(filters, now=None):
	"""Replace the `overdue` flag in list filters with the overdue conditions.

	The due_date condition replaces any due_date filter the user had; an existing status filter is
	narrowed to the open statuses it matches, so it still combines with the user's choice.
	"""
	filters = frappe._dict(filters or {})
	if not cint(filters.pop("overdue", 0)):
		return filters

	filters["due_date"] = get_overdue_due_date_filter(now)
	if "status" in filters:
		allowed = [s for s in _statuses_matching(filters["status"]) if s not in CLOSED_TASK_STATUSES]
		filters["status"] = ["in", allowed]
	else:
		filters["status"] = ["not in", list(CLOSED_TASK_STATUSES)]
	return filters


def _statuses_matching(status_filter):
	"""Resolve a status filter to the task statuses it matches."""
	if isinstance(status_filter, list | tuple) and len(status_filter) == 2:
		operator_, value = status_filter
		operator_ = str(operator_).lower().strip()
	else:
		operator_, value = "=", status_filter

	def as_set(v):
		if isinstance(v, str):
			v = v.split(",")
		return {str(s).strip().casefold() for s in (v or [])}

	def like(pattern, status):
		regex = "".join(
			".*" if c == "%" else "." if c == "_" else re.escape(c) for c in str(pattern).casefold()
		)
		return re.fullmatch(regex, status) is not None

	matchers = {
		"=": lambda s: s == str(value).casefold(),
		"equals": lambda s: s == str(value).casefold(),
		"!=": lambda s: s != str(value).casefold(),
		"not equals": lambda s: s != str(value).casefold(),
		"in": lambda s: s in as_set(value),
		"not in": lambda s: s not in as_set(value),
		"like": lambda s: like(value, s),
		"not like": lambda s: not like(value, s),
		"is": lambda s: str(value).lower() == "set",
	}
	matcher = matchers.get(operator_, lambda s: True)
	return [status for status in TASK_STATUSES if matcher(status.casefold())]


def send_task_reminders():
	"""Scheduled every 5 minutes: notify assignees of tasks whose reminder time has passed, once."""
	if not get_task_reminder_settings().enabled:
		return

	for task in get_tasks_due_for_reminder():
		savepoint = f"task_reminder_{task.name}"
		frappe.db.savepoint(savepoint)
		try:
			send_task_reminder(task)
			if not frappe.flags.in_test:
				frappe.db.commit()  # nosemgrep
		except Exception:
			frappe.db.rollback(save_point=savepoint)
			frappe.log_error(
				title="Task reminder failed", reference_doctype="CRM Task", reference_name=task.name
			)


def get_tasks_due_for_reminder(now=None):
	now = now or now_datetime()
	Task = frappe.qb.DocType("CRM Task")
	reminder_time_passed = reduce(
		operator.or_,
		[
			(Task.remind_me == option) & (Task.due_date <= now + offset)
			for option, offset in REMINDER_OFFSETS.items()
		],
	)
	return (
		frappe.qb.from_(Task)
		.select(
			Task.name,
			Task.title,
			Task.owner,
			Task.due_date,
			Task.assigned_to,
			Task.reference_doctype,
			Task.reference_docname,
		)
		.where(Task.due_date.isnotnull())
		.where(Task.status.isnull() | Task.status.notin(CLOSED_TASK_STATUSES))
		.where(Task.assigned_to.isnotnull() & (Task.assigned_to != ""))
		.where(Task.reminder_sent_at.isnull())
		.where(reminder_time_passed)
		.orderby(Task.due_date)
		.run(as_dict=True)
	)


def send_task_reminder(task):
	# A disabled assignee is only marked, so the task is not retried on every run
	if cint(frappe.db.get_value("User", task.assigned_to, "enabled")):
		is_lead_or_deal = task.reference_doctype in REMINDER_REFERENCE_DOCTYPES
		frappe.get_doc(
			{
				"doctype": "CRM Notification",
				"type": "Reminder",
				"from_user": task.owner,
				"to_user": task.assigned_to,
				"notification_type_doctype": "CRM Task",
				"notification_type_doc": task.name,
				"reference_doctype": task.reference_doctype if is_lead_or_deal else None,
				"reference_name": task.reference_docname if is_lead_or_deal else None,
				"notification_text": get_reminder_text(task),
			}
		).insert(ignore_permissions=True, ignore_links=True)

	frappe.db.set_value("CRM Task", task.name, "reminder_sent_at", now_datetime(), update_modified=False)


def get_reminder_text(task):
	# Data fields may already be stored escaped; unescape first so the title is escaped exactly once
	title = escape_html(html.unescape(task.title or ""))
	due = escape_html(format_datetime(task.due_date))
	return f"<b>Reminder:</b> <i>{title}</i> is due at {due}"
