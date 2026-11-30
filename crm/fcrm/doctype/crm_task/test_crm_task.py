# Copyright (c) 2023, Frappe Technologies Pvt. Ltd. and Contributors
# See license.txt

from datetime import datetime, timedelta
from unittest.mock import patch

import frappe

from crm.fcrm.doctype.crm_task.crm_task import (
	OVERDUE_FLOOR,
	REMINDER_OFFSETS,
	apply_overdue_filter,
	get_reminder_time,
	send_task_reminders,
)
from crm.tests import CRMTestCase as FrappeTestCase

try:
	from frappe.tests.utils import change_settings
except ImportError:
	from frappe.tests import change_settings

NOW = datetime(2026, 11, 30, 12, 0, 0)
OVERDUE_DUE_DATE = ["between", [OVERDUE_FLOOR, NOW - timedelta(microseconds=1)]]
ASSIGNEE = "crm.user1@example.com"


class TestCRMTask(FrappeTestCase):
	def tearDown(self) -> None:
		frappe.db.rollback()

	def test_task_creation(self):
		"""Test creating a basic task"""
		task = create_test_task(
			title="Test Task",
			description="Test task description",
			status="Todo",
			priority="Medium",
		)

		self.assertTrue(task.name)
		self.assertEqual(task.title, "Test Task")
		self.assertEqual(task.status, "Todo")
		self.assertEqual(task.priority, "Medium")

	def test_task_assignment_on_creation(self):
		"""Test that task is assigned to user on creation"""
		task = create_test_task(
			title="Assigned Task",
			assigned_to="Administrator",
		)

		# Verify task was assigned to exactly one user
		assignees = task.get_assigned_users()
		self.assertEqual(assignees, {"Administrator"})

	def test_update_assigned_user(self):
		"""Test updating assigned user unassigns previous and assigns new user"""
		# Create test user if not exists
		if not frappe.db.exists("User", "test@example.com"):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": "test@example.com",
					"first_name": "Test",
				}
			).insert()

		# Create task with initial assignment
		task = create_test_task(
			title="Reassign Task",
			assigned_to="Administrator",
		)

		# Verify initial assignment
		assignees = task.get_assigned_users()
		self.assertIn("Administrator", assignees)

		# Get fresh copy of the document to avoid timestamp mismatch
		task = frappe.get_doc("CRM Task", task.name)

		# Change assigned user
		task.assigned_to = "test@example.com"
		task.save()

		# Verify new assignment
		task.reload()
		self.assertEqual(task.assigned_to, "test@example.com")
		assignees_after = task.get_assigned_users()
		self.assertIn("test@example.com", assignees_after)
		self.assertNotIn("Administrator", assignees_after)

	def test_task_with_reference_doctype(self):
		"""Test creating task with reference to another document"""
		# Create a deal for reference
		org = frappe.get_doc(
			{
				"doctype": "CRM Organization",
				"organization_name": "Task Reference Org",
			}
		).insert()

		deal = frappe.get_doc(
			{
				"doctype": "CRM Deal",
				"organization": org.name,
			}
		).insert()

		# Create task with reference
		task = create_test_task(
			title="Deal Task",
			reference_doctype="CRM Deal",
			reference_docname=deal.name,
		)

		self.assertEqual(task.reference_doctype, "CRM Deal")
		self.assertEqual(task.reference_docname, deal.name)

	def test_task_due_date(self):
		"""Test task with due date"""
		task = create_test_task(
			title="Due Date Task",
			due_date="2026-12-31 23:59:59",
			start_date="2026-01-01",
		)

		self.assertTrue(task.due_date)
		self.assertTrue(task.start_date)

	def test_task_priority_ordering(self):
		"""Test that tasks can be ordered by priority for proper display"""
		# Create tasks with different priorities
		low_task = create_test_task(
			title="Low Priority Task",
			priority="Low",
			status="Todo",
		)
		medium_task = create_test_task(
			title="Medium Priority Task",
			priority="Medium",
			status="Todo",
		)
		high_task = create_test_task(
			title="High Priority Task",
			priority="High",
			status="Todo",
		)

		# Verify priorities are set
		self.assertEqual(low_task.priority, "Low")
		self.assertEqual(medium_task.priority, "Medium")
		self.assertEqual(high_task.priority, "High")

		# Test priority-based filtering
		high_priority_tasks = frappe.get_all(
			"CRM Task",
			filters={"priority": "High", "status": "Todo"},
			fields=["name", "priority"],
		)

		# Verify high priority task is in filtered results
		high_task_names = [t.name for t in high_priority_tasks]
		self.assertIn(high_task.name, high_task_names)
		self.assertNotIn(low_task.name, high_task_names)

	def test_task_status_workflow_and_filtering(self):
		"""Test task status transitions and filtering by status"""
		statuses = ["Backlog", "Todo", "In Progress", "Done", "Canceled"]

		task = create_test_task(title="Status Workflow Task", status="Backlog")
		initial_name = task.name

		# Test status transitions up to Done
		for status in statuses[1:4]:  # Backlog -> Todo -> In Progress -> Done
			task.status = status
			task.save()
			task.reload()
			self.assertEqual(task.status, status)

		# Test filtering by completed status (task should be Done now)
		done_tasks = frappe.get_all("CRM Task", filters={"status": "Done"}, fields=["name"])
		done_task_names = [str(t.name) for t in done_tasks]
		self.assertIn(str(initial_name), done_task_names)

		# Test filtering by active statuses (excluding Done and Canceled)
		task2 = create_test_task(title="Active Task", status="In Progress")
		active_tasks = frappe.get_all(
			"CRM Task",
			filters={"status": ["in", ["Backlog", "Todo", "In Progress"]]},
			fields=["name"],
		)
		active_task_names = [str(t.name) for t in active_tasks]
		self.assertIn(str(task2.name), active_task_names)
		self.assertNotIn(str(initial_name), active_task_names)  # task is Done, not active

		# Test Canceled status separately
		task3 = create_test_task(title="Canceled Task", status="Canceled")
		canceled_tasks = frappe.get_all("CRM Task", filters={"status": "Canceled"}, fields=["name"])
		canceled_task_names = [str(t.name) for t in canceled_tasks]
		self.assertIn(str(task3.name), canceled_task_names)

	def test_task_without_assigned_user(self):
		"""Test creating task without assigned user"""
		task = create_test_task(title="Unassigned Task")

		self.assertFalse(task.assigned_to)
		assignees = task.get_assigned_users()
		self.assertEqual(len(assignees), 0)

	def test_task_description(self):
		"""Test task with rich text description"""
		description = "<p>This is a <strong>rich text</strong> description</p>"
		task = create_test_task(
			title="Description Task",
			description=description,
		)

		self.assertEqual(task.description, description)

	def test_reassign_to_same_user(self):
		"""Test that reassigning to same user doesn't create duplicate assignments"""
		task = create_test_task(
			title="Same User Task",
			assigned_to="Administrator",
		)

		initial_assignees = task.get_assigned_users()
		initial_count = len(initial_assignees)

		# Get fresh copy of the document to avoid timestamp mismatch
		task = frappe.get_doc("CRM Task", task.name)

		# Save again without changing assigned_to
		task.save()

		# Verify no duplicate assignments
		task.reload()
		assignees_after = task.get_assigned_users()
		self.assertEqual(len(assignees_after), initial_count)
		self.assertIn("Administrator", assignees_after)


class TestCRMTaskReminders(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		ensure_user(ASSIGNEE)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def run_reminders_at(self, moment):
		# The job reads the clock only through crm_task.now_datetime; patching it freezes the job's
		# time without freezegun (frappe v15 pins a freezegun that breaks on Python 3.14)
		with patch("crm.fcrm.doctype.crm_task.crm_task.now_datetime", return_value=moment):
			send_task_reminders()

	def test_reminder_time_for_every_option(self):
		due = NOW
		self.assertEqual(get_reminder_time(due, "At due time"), NOW)
		self.assertEqual(get_reminder_time(due, "15 minutes before"), NOW - timedelta(minutes=15))
		self.assertEqual(get_reminder_time(due, "1 hour before"), NOW - timedelta(hours=1))
		self.assertEqual(get_reminder_time(due, "1 day before"), NOW - timedelta(days=1))
		self.assertEqual(get_reminder_time("2026-11-30 12:00:00", "1 hour before"), NOW - timedelta(hours=1))
		for option in ("None", "", None):
			self.assertIsNone(get_reminder_time(due, option))
		self.assertIsNone(get_reminder_time(None, "At due time"))

	def test_reminder_fires_exactly_at_reminder_time_for_every_option(self):
		for option, offset in REMINDER_OFFSETS.items():
			with self.subTest(option=option):
				due = NOW + timedelta(days=3)
				task = create_reminder_task(remind_me=option, due_date=due)
				reminder_time = due - offset

				self.run_reminders_at(reminder_time - timedelta(seconds=1))
				self.assertEqual(count_reminders(task), 0)
				self.assertIsNone(frappe.db.get_value("CRM Task", task.name, "reminder_sent_at"))

				self.run_reminders_at(reminder_time)
				self.assertEqual(count_reminders(task), 1)
				self.assertIsNotNone(frappe.db.get_value("CRM Task", task.name, "reminder_sent_at"))

				self.run_reminders_at(reminder_time + timedelta(seconds=1))
				self.assertEqual(count_reminders(task), 1)

	def test_no_reminder_for_none_or_blank_option(self):
		blank = create_reminder_task(due_date=NOW - timedelta(days=1))
		frappe.db.set_value("CRM Task", blank.name, "remind_me", "")
		none = create_reminder_task(remind_me="None", due_date=NOW - timedelta(days=1))

		self.run_reminders_at(NOW + timedelta(days=2))
		for task in (blank, none):
			self.assertEqual(count_reminders(task), 0)
			self.assertIsNone(frappe.db.get_value("CRM Task", task.name, "reminder_sent_at"))

	def test_exactly_one_reminder_after_two_runs(self):
		lead = frappe.get_doc({"doctype": "CRM Lead", "first_name": "Reminder Lead"}).insert()
		task = create_reminder_task(
			title="Call back <Acme>",
			remind_me="15 minutes before",
			due_date=NOW + timedelta(minutes=10),
			reference_doctype="CRM Lead",
			reference_docname=lead.name,
		)

		self.run_reminders_at(NOW)
		self.run_reminders_at(NOW + timedelta(minutes=5))

		notifications = get_reminders(task)
		self.assertEqual(len(notifications), 1)
		notification = notifications[0]
		self.assertEqual(notification.to_user, ASSIGNEE)
		self.assertEqual(notification.from_user, "Administrator")
		self.assertEqual(notification.reference_doctype, "CRM Lead")
		self.assertEqual(notification.reference_name, lead.name)
		self.assertIn("&lt;Acme&gt;", notification.notification_text)
		self.assertIn("<b>Reminder:</b>", notification.notification_text)
		self.assertIsNotNone(frappe.db.get_value("CRM Task", task.name, "reminder_sent_at"))

	def test_reminder_links_deal(self):
		org = frappe.get_doc({"doctype": "CRM Organization", "organization_name": "Reminder Org"}).insert()
		deal = frappe.get_doc({"doctype": "CRM Deal", "organization": org.name}).insert()
		task = create_reminder_task(
			remind_me="At due time",
			due_date=NOW - timedelta(minutes=1),
			reference_doctype="CRM Deal",
			reference_docname=deal.name,
		)

		self.run_reminders_at(NOW)

		notification = get_reminders(task)[0]
		self.assertEqual(notification.reference_doctype, "CRM Deal")
		self.assertEqual(notification.reference_name, deal.name)

	def test_reminder_fires_when_owner_is_assignee(self):
		task = create_reminder_task(
			remind_me="At due time", due_date=NOW - timedelta(minutes=1), assigned_to="Administrator"
		)
		self.assertEqual(task.owner, "Administrator")

		self.run_reminders_at(NOW)

		notifications = get_reminders(task)
		self.assertEqual(len(notifications), 1)
		self.assertEqual(notifications[0].to_user, "Administrator")

	def test_changing_due_date_or_reminder_resets_and_fires_once_more(self):
		task = create_reminder_task(remind_me="At due time", due_date=NOW - timedelta(hours=1))
		self.run_reminders_at(NOW)
		self.assertEqual(count_reminders(task), 1)

		task.reload()
		task.due_date = NOW + timedelta(hours=1)
		task.save()
		self.assertIsNone(task.reminder_sent_at)
		self.run_reminders_at(NOW)
		self.assertEqual(count_reminders(task), 1)
		self.run_reminders_at(NOW + timedelta(hours=1))
		self.run_reminders_at(NOW + timedelta(hours=2))
		self.assertEqual(count_reminders(task), 2)

		task.reload()
		task.remind_me = "1 day before"
		task.save()
		self.assertIsNone(task.reminder_sent_at)
		self.run_reminders_at(NOW + timedelta(hours=2))
		self.run_reminders_at(NOW + timedelta(hours=3))
		self.assertEqual(count_reminders(task), 3)

	def test_status_or_assignee_change_does_not_reset(self):
		ensure_user("crm.user2@example.com")
		task = create_reminder_task(remind_me="At due time", due_date=NOW - timedelta(hours=1))
		self.run_reminders_at(NOW)
		task.reload()
		sent_at = task.reminder_sent_at
		self.assertIsNotNone(sent_at)

		task.status = "Done"
		task.save()
		task.status = "Todo"
		task.save()
		task.assigned_to = "crm.user2@example.com"
		task.save()
		# saving the due date as a string (as the client does) is not a change
		task.due_date = str(task.due_date)
		task.save()

		task.reload()
		self.assertEqual(task.reminder_sent_at, sent_at)
		self.run_reminders_at(NOW + timedelta(hours=1))
		self.assertEqual(count_reminders(task), 1)

	def test_done_canceled_and_unassigned_tasks_are_skipped(self):
		done = create_reminder_task(status="Done", remind_me="At due time", due_date=NOW - timedelta(hours=1))
		canceled = create_reminder_task(
			status="Canceled", remind_me="At due time", due_date=NOW - timedelta(hours=1)
		)
		unassigned = create_reminder_task(
			assigned_to=None, remind_me="At due time", due_date=NOW - timedelta(hours=1)
		)

		self.run_reminders_at(NOW)

		for task in (done, canceled, unassigned):
			self.assertEqual(count_reminders(task), 0)
			self.assertIsNone(frappe.db.get_value("CRM Task", task.name, "reminder_sent_at"))

	def test_disabled_assignee_is_marked_without_notification(self):
		email = "crm.reminder.disabled@example.com"
		ensure_user(email)
		task = create_reminder_task(
			assigned_to=email, remind_me="At due time", due_date=NOW - timedelta(hours=1)
		)
		frappe.db.set_value("User", email, "enabled", 0)

		self.run_reminders_at(NOW)

		self.assertEqual(count_reminders(task), 0)
		self.assertIsNotNone(frappe.db.get_value("CRM Task", task.name, "reminder_sent_at"))

	def test_disabled_setting_sends_nothing_and_marks_nothing(self):
		task = create_reminder_task(remind_me="At due time", due_date=NOW - timedelta(hours=1))

		with change_settings("FCRM Settings", {"enable_task_reminders": 0}):
			self.run_reminders_at(NOW)
		self.assertEqual(count_reminders(task), 0)
		self.assertIsNone(frappe.db.get_value("CRM Task", task.name, "reminder_sent_at"))

		with change_settings("FCRM Settings", {"enable_task_reminders": 1}):
			self.run_reminders_at(NOW)
		self.assertEqual(count_reminders(task), 1)

	def test_default_reminder_applied_on_insert(self):
		settings = {"enable_task_reminders": 1, "default_task_reminder": "15 minutes before"}
		with change_settings("FCRM Settings", settings):
			with_due = create_test_task(title="With due", due_date=NOW)
			without_due = create_test_task(title="Without due")
			explicit_none = create_test_task(title="Opted out", due_date=NOW, remind_me="None")
			explicit = create_test_task(title="Explicit", due_date=NOW, remind_me="1 day before")

			self.assertEqual(with_due.remind_me, "15 minutes before")
			self.assertFalse(without_due.remind_me)
			self.assertEqual(explicit_none.remind_me, "None")
			self.assertEqual(explicit.remind_me, "1 day before")

			# the default applies on insert only
			without_due.due_date = NOW
			without_due.save()
			self.assertFalse(without_due.remind_me)

		with change_settings("FCRM Settings", {"enable_task_reminders": 0}):
			self.assertFalse(create_test_task(title="Reminders off", due_date=NOW).remind_me)

	def test_reminder_notification_routes(self):
		lead = frappe.get_doc({"doctype": "CRM Lead", "first_name": "Route Lead"}).insert()
		with_lead = create_reminder_task(
			assigned_to="Administrator",
			remind_me="At due time",
			due_date=NOW - timedelta(minutes=1),
			reference_doctype="CRM Lead",
			reference_docname=lead.name,
		)
		standalone = create_reminder_task(
			assigned_to="Administrator", remind_me="At due time", due_date=NOW - timedelta(minutes=1)
		)
		self.run_reminders_at(NOW)

		from crm.api.notifications import get_notifications

		reminders = {n["notification_type_doc"]: n for n in get_notifications() if n["type"] == "Reminder"}
		self.assertEqual(reminders[str(with_lead.name)]["route_name"], "Lead")
		self.assertEqual(reminders[str(with_lead.name)]["reference_name"], lead.name)
		self.assertEqual(reminders[str(with_lead.name)]["hash"], "#tasks")
		self.assertEqual(reminders[str(standalone.name)]["route_name"], "Tasks")

		frappe.db.delete("CRM Lead", lead.name)
		reminders = {n["notification_type_doc"]: n for n in get_notifications() if n["type"] == "Reminder"}
		self.assertEqual(reminders[str(with_lead.name)]["route_name"], "Tasks")


class TestApplyOverdueFilter(FrappeTestCase):
	def test_without_status_filter(self):
		filters = apply_overdue_filter({"overdue": 1, "priority": "High"}, now=NOW)
		self.assertNotIn("overdue", filters)
		self.assertEqual(filters["due_date"], OVERDUE_DUE_DATE)
		self.assertEqual(filters["status"], ["not in", ["Done", "Canceled"]])
		self.assertEqual(filters["priority"], "High")

	def test_with_open_status_filter(self):
		filters = apply_overdue_filter({"overdue": 1, "status": "Todo"}, now=NOW)
		self.assertEqual(filters["status"], ["in", ["Todo"]])

	def test_status_list_including_done(self):
		filters = apply_overdue_filter({"overdue": 1, "status": ["in", ["Todo", "Done"]]}, now=NOW)
		self.assertEqual(filters["status"], ["in", ["Todo"]])
		filters = apply_overdue_filter({"overdue": 1, "status": ["not in", ["Backlog"]]}, now=NOW)
		self.assertEqual(filters["status"], ["in", ["Todo", "In Progress"]])
		filters = apply_overdue_filter({"overdue": 1, "status": "Done"}, now=NOW)
		self.assertEqual(filters["status"], ["in", []])

	def test_due_date_filter_is_replaced(self):
		filters = apply_overdue_filter({"overdue": 1, "due_date": [">", "2020-01-01"]}, now=NOW)
		self.assertEqual(filters["due_date"], OVERDUE_DUE_DATE)

	def test_falsy_flag_is_only_removed(self):
		filters = apply_overdue_filter({"overdue": 0, "status": "Done"}, now=NOW)
		self.assertEqual(dict(filters), {"status": "Done"})


def ensure_user(email):
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": email.split("@")[0],
				"send_welcome_email": 0,
				"roles": [{"role": "Sales User"}],
			}
		).insert(ignore_permissions=True)
	return email


def create_reminder_task(**kwargs):
	data = {"title": "Reminder Task", "status": "Todo", "assigned_to": ASSIGNEE}
	data.update(kwargs)
	return create_test_task(**data)


def get_reminders(task):
	return frappe.get_all(
		"CRM Notification",
		filters={
			"type": "Reminder",
			"notification_type_doctype": "CRM Task",
			"notification_type_doc": task.name,
		},
		fields=["*"],
	)


def count_reminders(task):
	return len(get_reminders(task))


def create_test_task(**kwargs):
	"""Helper function to create a CRM Task for testing"""
	data = {"doctype": "CRM Task"}
	data.update(kwargs)
	return frappe.get_doc(data).insert()
