# Copyright (c) 2023, Frappe Technologies Pvt. Ltd. and Contributors
# See license.txt

from contextlib import contextmanager
from datetime import timedelta
from unittest.mock import patch

import frappe
from frappe.utils import get_datetime, now_datetime

from crm.fcrm.doctype.crm_task.crm_task import REMINDER_OFFSETS, send_task_reminders
from crm.tests import CRMTestCase as FrappeTestCase

NOW_DATETIME = "crm.fcrm.doctype.crm_task.crm_task.now_datetime"
REMINDER_SETTINGS = ("enable_task_reminders", "default_task_reminder")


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


def create_test_task(**kwargs):
	"""Helper function to create a CRM Task for testing"""
	data = {"doctype": "CRM Task"}
	data.update(kwargs)
	return frappe.get_doc(data).insert()


@contextmanager
def frozen_now(dt):
	"""Freeze the clock seen by the CRM Task controller and the reminder job."""
	with patch(NOW_DATETIME, return_value=get_datetime(dt)):
		yield


def ensure_user(email, roles=("Sales User",)):
	"""Create a CRM test user (crm/tests/test_records.json style) if it doesn't exist yet."""
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": email.split("@")[0],
				"enabled": 1,
				"user_type": "System User",
				"send_welcome_email": 0,
				"roles": [{"role": role} for role in roles],
			}
		).insert(ignore_permissions=True)
	return email


def get_stored_single(fieldname):
	"""Raw stored FCRM Settings value (None when no row exists), bypassing the singles cache."""
	rows = frappe.db.sql(
		"select value from `tabSingles` where doctype='FCRM Settings' and field=%s", fieldname
	)
	return rows[0][0] if rows else None


def snapshot_reminder_settings():
	return {field: get_stored_single(field) for field in REMINDER_SETTINGS}


def restore_reminder_settings(snapshot):
	for field, value in snapshot.items():
		if get_stored_single(field) != value:
			frappe.db.set_single_value("FCRM Settings", field, value, update_modified=False)
	# A rollback reverts the table but not the singles caches filled during the test.
	if isinstance(getattr(frappe.db, "value_cache", None), dict):
		frappe.db.value_cache.pop("FCRM Settings", None)
	frappe.clear_document_cache("FCRM Settings", "FCRM Settings")


def delete_tasks(names):
	"""Delete test tasks with everything the reminder job and assignment created for them."""
	for name in names:
		frappe.db.delete("CRM Notification", {"notification_type_doctype": "CRM Task", "notification_type_doc": str(name)})
		frappe.db.delete("ToDo", {"reference_type": "CRM Task", "reference_name": str(name)})
		frappe.db.delete("CRM Task", {"name": name})


def reminder_count(task_name):
	return frappe.db.count(
		"CRM Notification",
		{"type": "Reminder", "notification_type_doctype": "CRM Task", "notification_type_doc": str(task_name)},
	)


class TestCRMTaskReminders(FrappeTestCase):
	"""send_task_reminders, the default reminder on insert and the reminder reset on change.

	The job commits once per task; frappe.db.commit is patched to a no-op so every record stays
	in the test transaction. tearDown still deletes the tracked records and restores the
	settings explicitly, in case anything got committed."""

	def setUp(self):
		frappe.set_user("Administrator")
		self.settings_snapshot = snapshot_reminder_settings()
		self.task_names = []
		self.commit_patch = patch("frappe.db.commit")
		self.commit_patch.start()

		frappe.db.set_single_value("FCRM Settings", "enable_task_reminders", 1)
		frappe.db.set_single_value("FCRM Settings", "default_task_reminder", "1 hour before")
		# Whole seconds: Datetime columns round-trip without surprises.
		self.base = now_datetime().replace(microsecond=0)

	def tearDown(self):
		self.commit_patch.stop()
		frappe.set_user("Administrator")
		frappe.db.rollback()
		# Normally a no-op after the rollback; removes anything that did get committed.
		delete_tasks(self.task_names)
		restore_reminder_settings(self.settings_snapshot)
		frappe.db.commit()

	# helpers

	def make_task(self, at=None, **kwargs):
		values = {
			"title": f"Reminder test {frappe.generate_hash(length=6)}",
			"status": "Todo",
			"assigned_to": "Administrator",
		}
		values.update(kwargs)
		with frozen_now(at or self.base):
			task = create_test_task(**values)
		self.task_names.append(task.name)
		return task

	def run_job(self, at):
		with frozen_now(at):
			send_task_reminders()

	def sent_at(self, task):
		return frappe.db.get_value("CRM Task", task.name, "reminder_sent_at")

	# reminder timing

	def test_reminder_timing_for_every_option(self):
		for option, offset in REMINDER_OFFSETS.items():
			with self.subTest(option=option):
				due = self.base + timedelta(days=2)
				task = self.make_task(due_date=due, remind_before=option)
				reminder_time = due - timedelta(minutes=offset)

				self.run_job(at=reminder_time - timedelta(minutes=1))
				self.assertEqual(reminder_count(task.name), 0)
				self.assertIsNone(self.sent_at(task))

				self.run_job(at=reminder_time + timedelta(minutes=1))
				self.assertEqual(reminder_count(task.name), 1)
				self.assertEqual(get_datetime(self.sent_at(task)), reminder_time + timedelta(minutes=1))

	def test_reminder_fires_exactly_at_reminder_time(self):
		due = self.base + timedelta(days=2)
		task = self.make_task(due_date=due, remind_before="1 hour before")
		self.run_job(at=due - timedelta(hours=1))
		self.assertEqual(reminder_count(task.name), 1)

	def test_none_and_blank_reminders_never_fire(self):
		due = self.base + timedelta(hours=2)
		explicit_none = self.make_task(due_date=due, remind_before="None")
		# A past due date gets no default, so remind_before stays blank.
		blank = self.make_task(due_date=self.base - timedelta(hours=2))
		self.assertFalse(blank.remind_before)

		self.run_job(at=due + timedelta(days=3))
		self.assertEqual(reminder_count(explicit_none.name), 0)
		self.assertEqual(reminder_count(blank.name), 0)
		self.assertIsNone(self.sent_at(explicit_none))
		self.assertIsNone(self.sent_at(blank))

	def test_no_duplicate_reminders(self):
		due = self.base + timedelta(hours=1)
		task = self.make_task(due_date=due, remind_before="At due time")
		self.run_job(at=due + timedelta(minutes=1))
		self.run_job(at=due + timedelta(minutes=6))
		self.run_job(at=due + timedelta(days=1))
		self.assertEqual(reminder_count(task.name), 1)

	# reset on change

	def test_due_date_change_resets_and_fires_once_more(self):
		due = self.base + timedelta(hours=1)
		task = self.make_task(due_date=due, remind_before="At due time")
		self.run_job(at=due + timedelta(minutes=1))
		self.assertEqual(reminder_count(task.name), 1)
		self.assertIsNotNone(self.sent_at(task))

		new_due = due + timedelta(hours=3)
		task = frappe.get_doc("CRM Task", task.name)
		task.due_date = new_due
		with frozen_now(due + timedelta(minutes=2)):
			task.save()
		self.assertIsNone(self.sent_at(task))

		# The new reminder time hasn't come yet.
		self.run_job(at=due + timedelta(minutes=5))
		self.assertEqual(reminder_count(task.name), 1)

		self.run_job(at=new_due + timedelta(minutes=1))
		self.run_job(at=new_due + timedelta(minutes=6))
		self.assertEqual(reminder_count(task.name), 2)

	def test_remind_before_change_resets_and_fires_once_more(self):
		due = self.base + timedelta(hours=2)
		task = self.make_task(due_date=due, remind_before="15 minutes before")
		now = due - timedelta(minutes=14)
		self.run_job(at=now)
		self.assertEqual(reminder_count(task.name), 1)

		task = frappe.get_doc("CRM Task", task.name)
		task.remind_before = "1 day before"
		with frozen_now(now):
			task.save()
		self.assertIsNone(self.sent_at(task))

		self.run_job(at=now + timedelta(minutes=1))
		self.run_job(at=now + timedelta(minutes=6))
		self.assertEqual(reminder_count(task.name), 2)

	def test_unrelated_change_keeps_reminder_sent(self):
		due = self.base + timedelta(hours=1)
		task = self.make_task(due_date=due, remind_before="At due time")
		self.run_job(at=due + timedelta(minutes=1))
		sent_at = self.sent_at(task)
		self.assertIsNotNone(sent_at)

		task = frappe.get_doc("CRM Task", task.name)
		task.status = "In Progress"
		task.title = task.title + " (edited)"
		task.save()
		self.assertEqual(self.sent_at(task), sent_at)

		self.run_job(at=due + timedelta(minutes=10))
		self.assertEqual(reminder_count(task.name), 1)

	# exclusions

	def test_done_and_canceled_tasks_are_excluded(self):
		due = self.base + timedelta(hours=1)
		done = self.make_task(due_date=due, remind_before="At due time", status="Done")
		canceled = self.make_task(due_date=due, remind_before="At due time", status="Canceled")
		self.run_job(at=due + timedelta(minutes=1))
		self.assertEqual(reminder_count(done.name), 0)
		self.assertEqual(reminder_count(canceled.name), 0)
		self.assertIsNone(self.sent_at(done))
		self.assertIsNone(self.sent_at(canceled))

	def test_task_without_assignee_is_skipped(self):
		due = self.base + timedelta(hours=1)
		task = self.make_task(due_date=due, remind_before="At due time", assigned_to=None)
		self.run_job(at=due + timedelta(minutes=1))
		self.assertEqual(reminder_count(task.name), 0)
		self.assertIsNone(self.sent_at(task))

	def test_task_without_due_date_is_skipped(self):
		task = self.make_task(remind_before="At due time")
		self.run_job(at=self.base + timedelta(days=5))
		self.assertEqual(reminder_count(task.name), 0)

	def test_disabled_settings_send_nothing(self):
		due = self.base + timedelta(hours=1)
		task = self.make_task(due_date=due, remind_before="At due time")
		frappe.db.set_single_value("FCRM Settings", "enable_task_reminders", 0)

		self.run_job(at=due + timedelta(minutes=1))
		self.assertEqual(reminder_count(task.name), 0)
		self.assertIsNone(self.sent_at(task))

		# Turning reminders back on fires the passed reminder once.
		frappe.db.set_single_value("FCRM Settings", "enable_task_reminders", 1)
		self.run_job(at=due + timedelta(minutes=6))
		self.run_job(at=due + timedelta(minutes=11))
		self.assertEqual(reminder_count(task.name), 1)

	# default reminder on insert

	def test_default_reminder_applied_when_blank_and_due_in_future(self):
		frappe.db.set_single_value("FCRM Settings", "default_task_reminder", "15 minutes before")
		task = self.make_task(due_date=self.base + timedelta(days=1))
		self.assertEqual(task.remind_before, "15 minutes before")
		self.assertEqual(frappe.db.get_value("CRM Task", task.name, "remind_before"), "15 minutes before")

	def test_explicit_none_is_kept(self):
		task = self.make_task(due_date=self.base + timedelta(days=1), remind_before="None")
		self.assertEqual(frappe.db.get_value("CRM Task", task.name, "remind_before"), "None")

	def test_past_due_date_gets_no_default(self):
		task = self.make_task(due_date=self.base - timedelta(hours=1))
		self.assertFalse(frappe.db.get_value("CRM Task", task.name, "remind_before"))

	def test_no_due_date_gets_no_default(self):
		task = self.make_task()
		self.assertFalse(frappe.db.get_value("CRM Task", task.name, "remind_before"))

	# notification content

	def test_notification_fields_for_lead_and_deal(self):
		assignee = ensure_user("crm.user1@example.com")
		lead = frappe.get_doc({"doctype": "CRM Lead", "first_name": "Reminder Lead"}).insert(
			ignore_permissions=True
		)
		org = frappe.get_doc(
			{"doctype": "CRM Organization", "organization_name": f"Reminder Org {frappe.generate_hash(length=6)}"}
		).insert(ignore_permissions=True)
		deal = frappe.get_doc({"doctype": "CRM Deal", "organization": org.name}).insert(ignore_permissions=True)

		due = self.base + timedelta(hours=1)
		for reference_doctype, reference_docname in (("CRM Lead", lead.name), ("CRM Deal", deal.name)):
			with self.subTest(reference_doctype=reference_doctype):
				task = self.make_task(
					title=f"Follow up {reference_doctype}",
					due_date=due,
					remind_before="1 hour before",
					assigned_to=assignee,
					reference_doctype=reference_doctype,
					reference_docname=reference_docname,
				)
				self.run_job(at=due - timedelta(minutes=59))

				notifications = frappe.get_all(
					"CRM Notification",
					filters={"type": "Reminder", "notification_type_doc": str(task.name)},
					fields=[
						"type",
						"to_user",
						"from_user",
						"notification_type_doctype",
						"notification_type_doc",
						"reference_doctype",
						"reference_name",
						"notification_text",
						"read",
					],
				)
				self.assertEqual(len(notifications), 1)
				notification = notifications[0]
				self.assertEqual(notification.type, "Reminder")
				self.assertEqual(notification.to_user, assignee)
				self.assertEqual(notification.from_user, "Administrator")
				self.assertEqual(notification.notification_type_doctype, "CRM Task")
				self.assertEqual(notification.notification_type_doc, str(task.name))
				self.assertEqual(notification.reference_doctype, reference_doctype)
				self.assertEqual(notification.reference_name, reference_docname)
				self.assertIn("Reminder", notification.notification_text)
				self.assertIn(task.title, notification.notification_text)
				self.assertFalse(notification.read)

	def test_self_assigned_task_gets_reminder(self):
		# notify_user skips owner == assignee; reminders must not.
		due = self.base + timedelta(hours=1)
		task = self.make_task(due_date=due, remind_before="At due time", assigned_to="Administrator")
		self.run_job(at=due)
		notification = frappe.get_all(
			"CRM Notification",
			filters={"type": "Reminder", "notification_type_doc": str(task.name)},
			fields=["to_user", "reference_doctype", "reference_name"],
		)
		self.assertEqual(len(notification), 1)
		self.assertEqual(notification[0].to_user, "Administrator")
		self.assertFalse(notification[0].reference_name)

	def test_only_system_manager_can_run_job(self):
		frappe.set_user(ensure_user("crm.user1@example.com"))
		with self.assertRaises(frappe.PermissionError):
			send_task_reminders()
