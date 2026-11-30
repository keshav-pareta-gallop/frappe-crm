# Copyright (c) 2025, Frappe Technologies Pvt. Ltd. and Contributors
# See license.txt

import json
from datetime import timedelta
from unittest.mock import patch

import frappe
from frappe.utils import now_datetime

from crm.fcrm.doctype.crm_dashboard.crm_dashboard import (
	create_default_manager_dashboard,
	default_manager_dashboard_layout,
)
from crm.fcrm.doctype.crm_task.test_crm_task import (
	create_test_task,
	delete_tasks,
	get_stored_single,
	restore_reminder_settings,
	snapshot_reminder_settings,
)
from crm.patches.v1_0 import add_task_reminders
from crm.tests import CRMTestCase as FrappeTestCase

MANAGER_DASHBOARD = "Manager Dashboard"
TASK_QUICK_ENTRY = "CRM Task-Quick Entry"


def old_default_layout():
	"""The Manager Dashboard layout as it shipped before this patch: no overdue_tasks card and
	the row-2 spacer at x=8, w=12."""
	layout = [item for item in json.loads(default_manager_dashboard_layout()) if item["name"] != "overdue_tasks"]
	for item in layout:
		if item["name"] == "spacer":
			item["layout"].update({"x": 8, "y": 2, "w": 12})
	return layout


def items_named(layout, name):
	return [item for item in layout if item.get("name") == name]


def bounds(item):
	return {k: item["layout"][k] for k in ("x", "y", "w", "h")}


class TestAddTaskRemindersPatch(FrappeTestCase):
	"""crm.patches.v1_0.add_task_reminders: idempotent, places the card, keeps task rows intact."""

	def setUp(self):
		frappe.set_user("Administrator")
		self.settings_snapshot = snapshot_reminder_settings()
		self.commit_patch = patch("frappe.db.commit")
		self.commit_patch.start()
		self.task_names = []
		create_default_manager_dashboard()

	def tearDown(self):
		self.commit_patch.stop()
		frappe.db.rollback()
		delete_tasks(self.task_names)
		restore_reminder_settings(self.settings_snapshot)
		frappe.db.commit()

	def set_dashboard_layout(self, layout):
		frappe.db.set_value("CRM Dashboard", MANAGER_DASHBOARD, "layout", json.dumps(layout))

	def dashboard_layout(self):
		return json.loads(frappe.db.get_value("CRM Dashboard", MANAGER_DASHBOARD, "layout"))

	def quick_entry_fields(self):
		layout = json.loads(frappe.db.get_value("CRM Fields Layout", TASK_QUICK_ENTRY, "layout"))
		return [
			field
			for column in add_task_reminders._iter_columns(layout)
			for field in column.get("fields") or []
		]

	# dashboard

	def test_card_goes_into_old_default_spacer_slot(self):
		self.set_dashboard_layout(old_default_layout())

		add_task_reminders.execute()

		layout = self.dashboard_layout()
		cards = items_named(layout, "overdue_tasks")
		self.assertEqual(len(cards), 1)
		self.assertEqual(cards[0]["type"], "number_chart")
		self.assertEqual(cards[0]["layout"]["i"], "overdue_tasks")
		self.assertEqual(bounds(cards[0]), {"x": 8, "y": 2, "w": 4, "h": 3})
		spacer = items_named(layout, "spacer")[0]
		self.assertEqual(bounds(spacer), {"x": 12, "y": 2, "w": 8, "h": 3})
		# Every other item is untouched.
		self.assertEqual(len(layout), len(old_default_layout()) + 1)

	def test_running_twice_leaves_exactly_one_card(self):
		self.set_dashboard_layout(old_default_layout())

		add_task_reminders.execute()
		after_first = self.dashboard_layout()
		add_task_reminders.execute()
		after_second = self.dashboard_layout()

		self.assertEqual(len(items_named(after_second, "overdue_tasks")), 1)
		self.assertEqual(after_first, after_second)

	def test_current_default_layout_is_left_alone(self):
		self.set_dashboard_layout(json.loads(default_manager_dashboard_layout()))
		add_task_reminders.execute()
		self.assertEqual(self.dashboard_layout(), json.loads(default_manager_dashboard_layout()))

	def test_customized_layout_gets_card_at_the_bottom(self):
		layout = old_default_layout()
		spacer = items_named(layout, "spacer")[0]
		spacer["layout"]["w"] = 10  # customized: no longer the untouched default spacer
		self.set_dashboard_layout(layout)
		bottom = max(item["layout"]["y"] + item["layout"]["h"] for item in layout)

		add_task_reminders.execute()
		add_task_reminders.execute()

		new_layout = self.dashboard_layout()
		cards = items_named(new_layout, "overdue_tasks")
		self.assertEqual(len(cards), 1)
		self.assertEqual(bounds(cards[0]), {"x": 0, "y": bottom, "w": 4, "h": 3})
		self.assertEqual(items_named(new_layout, "spacer")[0]["layout"]["w"], 10)

	# settings

	def test_settings_defaults_fill_only_missing_values(self):
		frappe.db.set_single_value("FCRM Settings", "enable_task_reminders", 0)
		frappe.db.delete("Singles", {"doctype": "FCRM Settings", "field": "default_task_reminder"})

		add_task_reminders.set_settings_defaults()

		self.assertEqual(str(get_stored_single("enable_task_reminders")), "0")
		self.assertEqual(get_stored_single("default_task_reminder"), "1 hour before")

	def test_settings_defaults_set_when_never_stored(self):
		frappe.db.delete(
			"Singles",
			{"doctype": "FCRM Settings", "field": ["in", ["enable_task_reminders", "default_task_reminder"]]},
		)
		add_task_reminders.set_settings_defaults()
		self.assertEqual(str(get_stored_single("enable_task_reminders")), "1")
		self.assertEqual(get_stored_single("default_task_reminder"), "1 hour before")

	def test_stored_default_reminder_is_kept(self):
		frappe.db.set_single_value("FCRM Settings", "default_task_reminder", "1 day before")
		add_task_reminders.set_settings_defaults()
		self.assertEqual(get_stored_single("default_task_reminder"), "1 day before")

	# quick entry layout

	def test_remind_before_added_after_due_date_once(self):
		if not frappe.db.exists("CRM Fields Layout", TASK_QUICK_ENTRY):
			self.skipTest("CRM Task-Quick Entry layout is not installed on this site")

		layout = json.loads(frappe.db.get_value("CRM Fields Layout", TASK_QUICK_ENTRY, "layout"))
		for column in add_task_reminders._iter_columns(layout):
			if "remind_before" in (column.get("fields") or []):
				column["fields"].remove("remind_before")
		frappe.db.set_value("CRM Fields Layout", TASK_QUICK_ENTRY, "layout", json.dumps(layout))
		self.assertNotIn("remind_before", self.quick_entry_fields())

		add_task_reminders.execute()
		add_task_reminders.execute()

		fields = self.quick_entry_fields()
		self.assertEqual(fields.count("remind_before"), 1)
		if "due_date" in fields:
			self.assertEqual(fields.index("remind_before"), fields.index("due_date") + 1)

	# task rows

	def test_existing_task_rows_are_unchanged(self):
		now = now_datetime().replace(microsecond=0)
		tasks = [
			create_test_task(title="Patch past task", due_date=now - timedelta(days=3), status="Todo"),
			create_test_task(title="Patch no due date", status="Backlog"),
			create_test_task(
				title="Patch future task", due_date=now + timedelta(days=3), remind_before="1 day before"
			),
		]
		self.task_names.extend(task.name for task in tasks)
		fields = ["name", "title", "status", "due_date", "remind_before", "reminder_sent_at", "modified"]
		names = [task.name for task in tasks]

		def rows():
			return {
				row.name: row
				for row in frappe.get_all("CRM Task", filters={"name": ["in", names]}, fields=fields)
			}

		before = rows()
		self.set_dashboard_layout(old_default_layout())
		add_task_reminders.execute()
		add_task_reminders.execute()
		self.assertEqual(rows(), before)
		self.assertFalse(before[tasks[0].name].remind_before)
