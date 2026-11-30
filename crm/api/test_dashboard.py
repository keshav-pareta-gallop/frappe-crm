# Copyright (c) 2025, Frappe Technologies Pvt. Ltd. and Contributors
# See license.txt

import json
from datetime import timedelta
from unittest.mock import patch

import frappe
from frappe.utils import now_datetime

from crm.api.dashboard import get_chart, get_dashboard, get_overdue_tasks
from crm.fcrm.doctype.crm_dashboard.crm_dashboard import create_default_manager_dashboard
from crm.fcrm.doctype.crm_task.test_crm_task import create_test_task, delete_tasks, ensure_user
from crm.tests import CRMTestCase as FrappeTestCase

SALES_USER = "crm.user1@example.com"
OTHER_SALES_USER = "crm.user2@example.com"
SALES_MANAGER = "crm.manager@example.com"


class TestOverdueTasksDashboard(FrappeTestCase):
	"""get_overdue_tasks and its role scoping through get_dashboard/get_chart.

	Counts are compared as deltas against a baseline, so tasks left by other tests don't matter."""

	def setUp(self):
		frappe.set_user("Administrator")
		ensure_user(SALES_USER)
		ensure_user(OTHER_SALES_USER)
		ensure_user(SALES_MANAGER, roles=("Sales Manager", "Sales User"))
		# get_dashboard commits when it creates the dashboard; keep everything in this transaction.
		self.commit_patch = patch("frappe.db.commit")
		self.commit_patch.start()
		self.task_names = []
		self.now = now_datetime().replace(microsecond=0)

	def tearDown(self):
		self.commit_patch.stop()
		frappe.set_user("Administrator")
		frappe.db.rollback()
		delete_tasks(self.task_names)
		frappe.db.commit()

	def make_task(self, due_date=None, status="Todo", assigned_to=None):
		task = create_test_task(
			title=f"Overdue test {frappe.generate_hash(length=6)}",
			status=status,
			due_date=due_date,
			assigned_to=assigned_to,
			# Explicitly off: these tests are about the overdue count, not reminders.
			remind_before="None",
		)
		self.task_names.append(task.name)
		return task

	def past(self, **kwargs):
		return self.now - timedelta(**kwargs)

	def future(self, **kwargs):
		return self.now + timedelta(**kwargs)

	def overdue_count(self, user=None):
		return get_overdue_tasks(user=user)["value"]

	def seed(self):
		"""Two overdue tasks for SALES_USER, one for OTHER_SALES_USER, plus tasks that must not count."""
		self.make_task(self.past(days=2), assigned_to=SALES_USER)
		self.make_task(self.past(minutes=5), status="In Progress", assigned_to=SALES_USER)
		self.make_task(self.past(hours=3), status="Backlog", assigned_to=OTHER_SALES_USER)
		# Not overdue:
		self.make_task(self.past(days=1), status="Done", assigned_to=SALES_USER)
		self.make_task(self.past(days=1), status="Canceled", assigned_to=OTHER_SALES_USER)
		self.make_task(self.future(hours=2), assigned_to=SALES_USER)
		self.make_task(None, assigned_to=SALES_USER)

	def test_payload_shape(self):
		data = get_overdue_tasks()
		self.assertEqual(data["title"], "Overdue tasks")
		self.assertTrue(data["tooltip"])
		self.assertIsInstance(data["value"], int)
		self.assertNotIn("delta", data)

	def test_counts_only_past_due_open_tasks(self):
		before_all = self.overdue_count()
		before_user = self.overdue_count(SALES_USER)
		before_other = self.overdue_count(OTHER_SALES_USER)

		self.seed()

		self.assertEqual(self.overdue_count(), before_all + 3)
		self.assertEqual(self.overdue_count(SALES_USER), before_user + 2)
		self.assertEqual(self.overdue_count(OTHER_SALES_USER), before_other + 1)

	def test_unassigned_overdue_task_counts_for_everyone_only(self):
		before_all = self.overdue_count()
		before_user = self.overdue_count(SALES_USER)
		self.make_task(self.past(days=1))
		self.assertEqual(self.overdue_count(), before_all + 1)
		self.assertEqual(self.overdue_count(SALES_USER), before_user)

	def test_date_range_is_ignored(self):
		self.make_task(self.past(days=400), assigned_to=SALES_USER)
		expected = self.overdue_count(SALES_USER)
		data = get_overdue_tasks(from_date="2000-01-01", to_date="2000-01-31", user=SALES_USER)
		self.assertEqual(data["value"], expected)

	def test_closing_a_task_removes_it_from_the_count(self):
		task = self.make_task(self.past(days=1), assigned_to=SALES_USER)
		before = self.overdue_count(SALES_USER)
		frappe.db.set_value("CRM Task", task.name, "status", "Done")
		self.assertEqual(self.overdue_count(SALES_USER), before - 1)

	def dashboard_overdue_value(self, **kwargs):
		layout = get_dashboard(**kwargs)
		items = [item for item in layout if item["name"] == "overdue_tasks"]
		self.assertEqual(len(items), 1)
		return items[0]["data"]["value"]

	def chart_overdue_value(self, user=None):
		return get_chart(name="overdue_tasks", type="number_chart", user=user)["value"]

	def test_sales_user_only_sees_own_overdue_count(self):
		create_default_manager_dashboard(force=True)
		before_user = self.overdue_count(SALES_USER)
		self.seed()
		expected = before_user + 2

		frappe.set_user(SALES_USER)
		# Whatever user is passed, a Sales User is scoped to themselves.
		self.assertEqual(self.chart_overdue_value(), expected)
		self.assertEqual(self.chart_overdue_value(user=OTHER_SALES_USER), expected)
		self.assertEqual(self.dashboard_overdue_value(), expected)
		self.assertEqual(self.dashboard_overdue_value(user=OTHER_SALES_USER), expected)

	def test_sales_manager_sees_all_or_chosen_user(self):
		create_default_manager_dashboard(force=True)
		before_all = self.overdue_count()
		before_other = self.overdue_count(OTHER_SALES_USER)
		self.seed()

		frappe.set_user(SALES_MANAGER)
		self.assertEqual(self.chart_overdue_value(), before_all + 3)
		self.assertEqual(self.chart_overdue_value(user=OTHER_SALES_USER), before_other + 1)
		self.assertEqual(self.dashboard_overdue_value(), before_all + 3)
		self.assertEqual(self.dashboard_overdue_value(user=OTHER_SALES_USER), before_other + 1)

	def test_default_dashboard_has_overdue_tasks_card(self):
		layout = json.loads(create_default_manager_dashboard(force=True))
		items = [item for item in layout if item["name"] == "overdue_tasks"]
		self.assertEqual(len(items), 1)
		self.assertEqual(items[0]["type"], "number_chart")
		self.assertEqual(
			{k: items[0]["layout"][k] for k in ("x", "y", "w", "h")}, {"x": 8, "y": 2, "w": 4, "h": 3}
		)
		spacer = next(item for item in layout if item["name"] == "spacer")
		self.assertEqual((spacer["layout"]["x"], spacer["layout"]["w"]), (12, 8))
