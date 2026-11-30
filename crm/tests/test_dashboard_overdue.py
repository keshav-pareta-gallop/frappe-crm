import json
from datetime import timedelta

import frappe
from frappe.utils import now_datetime

from crm.api.dashboard import get_dashboard, get_overdue_tasks
from crm.api.doc import get_data
from crm.fcrm.doctype.crm_dashboard.crm_dashboard import (
	create_default_manager_dashboard,
	default_manager_dashboard_layout,
)
from crm.patches.v1_0 import add_task_reminders
from crm.tests import CRMTestCase

MANAGER = "crm.manager@example.com"
USER_1 = "crm.user1@example.com"
USER_2 = "crm.user2@example.com"


class TestOverdueTasks(CRMTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		for email, roles in (
			(MANAGER, ["Sales Manager", "Sales User"]),
			(USER_1, ["Sales User"]),
			(USER_2, ["Sales User"]),
		):
			ensure_user(email, roles)
		create_default_manager_dashboard(force=True)

		self.baseline = get_overdue_tasks()["value"]
		self.baseline_user_1 = get_overdue_tasks(user=USER_1)["value"]

		past = now_datetime() - timedelta(days=2)
		future = now_datetime() + timedelta(days=2)
		self.overdue_1 = create_task("Overdue user 1", USER_1, "Todo", past, priority="High")
		self.overdue_2 = create_task("Overdue user 2", USER_2, "In Progress", past, priority="Low")
		self.future = create_task("Future", USER_1, "Todo", future)
		self.done = create_task("Done", USER_1, "Done", past)
		self.canceled = create_task("Canceled", USER_2, "Canceled", past)
		self.no_due = create_task("No due date", USER_1, "Todo", None)
		self.created = {
			t.name
			for t in (self.overdue_1, self.overdue_2, self.future, self.done, self.canceled, self.no_due)
		}

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def test_counts_only_overdue_tasks(self):
		self.assertEqual(get_overdue_tasks()["value"], self.baseline + 2)

	def test_counts_only_the_given_users_tasks(self):
		data = get_overdue_tasks(user=USER_1)
		self.assertEqual(data["value"], self.baseline_user_1 + 1)
		self.assertEqual(data["title"], "Overdue tasks")
		self.assertNotIn("delta", data)
		self.assertEqual(
			data["route"],
			{"name": "Tasks", "params": {"viewType": "list"}, "query": {"overdue": 1, "assigned_to": USER_1}},
		)
		self.assertNotIn("assigned_to", get_overdue_tasks()["route"]["query"])

	def test_sales_user_only_sees_own_overdue_count(self):
		frappe.set_user(USER_1)
		card = get_dashboard_card(user=USER_2)
		self.assertEqual(card["data"]["value"], self.baseline_user_1 + 1)
		self.assertEqual(card["data"]["route"]["query"]["assigned_to"], USER_1)

	def test_sales_manager_sees_everyones_overdue_count(self):
		frappe.set_user(MANAGER)
		self.assertEqual(get_dashboard_card()["data"]["value"], self.baseline + 2)
		self.assertEqual(
			get_dashboard_card(user=USER_2)["data"]["value"], get_overdue_tasks(user=USER_2)["value"]
		)

	def test_overdue_list_filter_returns_exactly_overdue_tasks(self):
		self.assertEqual(list_task_names() & self.created, {self.overdue_1.name, self.overdue_2.name})

	def test_overdue_list_filter_combines_with_other_filters(self):
		self.assertEqual(list_task_names({"priority": "High"}) & self.created, {self.overdue_1.name})
		self.assertEqual(list_task_names({"status": "Todo"}) & self.created, {self.overdue_1.name})
		self.assertEqual(list_task_names({"status": "Done"}) & self.created, set())
		# a due_date filter is replaced by the overdue condition
		self.assertEqual(
			list_task_names({"due_date": [">", "2099-01-01"]}) & self.created,
			{self.overdue_1.name, self.overdue_2.name},
		)

	def test_without_overdue_flag_list_is_unchanged(self):
		self.assertEqual(list_task_names(default_filters={}) & self.created, self.created)

	def test_overdue_list_filter_scopes_sales_user_to_own_tasks(self):
		frappe.set_user(USER_1)
		self.assertEqual(list_task_names() & self.created, {self.overdue_1.name})
		self.assertEqual(list_task_names({"assigned_to": USER_2}) & self.created, {self.overdue_1.name})

		frappe.set_user(MANAGER)
		self.assertEqual(list_task_names() & self.created, {self.overdue_1.name, self.overdue_2.name})

	def test_overdue_kanban_columns(self):
		columns = kanban_columns()
		self.assertEqual(columns["Todo"] & self.created, {self.overdue_1.name})
		self.assertEqual(columns["In Progress"] & self.created, {self.overdue_2.name})
		self.assertEqual(columns["Done"], set())
		self.assertEqual(columns["Canceled"], set())

		columns = kanban_columns({"status": "Todo"})
		self.assertEqual(columns["Todo"] & self.created, {self.overdue_1.name})
		self.assertEqual(columns["In Progress"], set())


class TestOverdueDashboardLayout(CRMTestCase):
	def tearDown(self):
		frappe.db.rollback()

	def test_default_dashboard_has_overdue_tasks_card(self):
		layout = {item["name"]: item for item in json.loads(create_default_manager_dashboard(force=True))}
		self.assertEqual(layout["overdue_tasks"]["type"], "number_chart")
		self.assertEqual(
			layout["overdue_tasks"]["layout"], {"x": 8, "y": 2, "w": 4, "h": 3, "i": "overdue_tasks"}
		)
		self.assertEqual(layout["spacer"]["layout"], {"x": 12, "y": 2, "w": 8, "h": 3, "i": "spacer"})


class TestAddTaskRemindersPatch(CRMTestCase):
	def tearDown(self):
		frappe.db.rollback()

	def test_patch_is_idempotent_and_keeps_task_rows(self):
		ensure_user(USER_1, ["Sales User"])
		create_task("Existing task", USER_1, "Todo", now_datetime() - timedelta(days=1))
		frappe.db.set_value("CRM Task", {"name": ["is", "set"]}, "remind_me", None, update_modified=False)

		frappe.db.delete(
			"Singles",
			{"doctype": "FCRM Settings", "field": ["in", ["enable_task_reminders", "default_task_reminder"]]},
		)
		set_quick_entry_layout_without_remind_me()
		set_old_default_dashboard()
		tasks_before = frappe.db.sql("select * from `tabCRM Task` order by name", as_dict=True)

		add_task_reminders.execute()
		first = snapshot()
		add_task_reminders.execute()
		self.assertEqual(snapshot(), first)

		self.assertEqual(
			frappe.db.sql("select * from `tabCRM Task` order by name", as_dict=True), tasks_before
		)
		self.assertEqual(
			first["settings"], {"enable_task_reminders": "1", "default_task_reminder": "1 hour before"}
		)
		fields = next(
			column["fields"]
			for column in iter_columns(json.loads(first["quick_entry"]))
			if "due_date" in column["fields"]
		)
		self.assertEqual(fields[fields.index("due_date") + 1], "remind_me")
		self.assertEqual(
			sorted(json.loads(first["dashboard"]), key=lambda i: i["name"]),
			sorted(json.loads(default_manager_dashboard_layout()), key=lambda i: i["name"]),
		)

	def test_patch_keeps_existing_settings(self):
		frappe.db.set_single_value("FCRM Settings", "enable_task_reminders", 0)
		frappe.db.set_single_value("FCRM Settings", "default_task_reminder", "1 day before")
		add_task_reminders.execute()
		self.assertEqual(frappe.db.get_single_value("FCRM Settings", "enable_task_reminders"), 0)
		self.assertEqual(frappe.db.get_single_value("FCRM Settings", "default_task_reminder"), "1 day before")


def ensure_user(email, roles):
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": email.split("@")[0],
				"send_welcome_email": 0,
				"roles": [{"role": role} for role in roles],
			}
		).insert(ignore_permissions=True)


def create_task(title, assigned_to, status, due_date, **kwargs):
	return frappe.get_doc(
		{
			"doctype": "CRM Task",
			"title": title,
			"assigned_to": assigned_to,
			"status": status,
			"due_date": due_date,
			**kwargs,
		}
	).insert(ignore_permissions=True)


def get_dashboard_card(user=None):
	return next(item for item in get_dashboard(user=user) if item["name"] == "overdue_tasks")


def list_task_names(filters=None, default_filters=None):
	result = get_data(
		doctype="CRM Task",
		filters=filters or {},
		order_by="modified desc",
		page_length=500,
		view={"view_type": "list"},
		default_filters={"overdue": 1} if default_filters is None else default_filters,
	)
	return {row["name"] for row in result["data"]}


def kanban_columns(filters=None):
	result = get_data(
		doctype="CRM Task",
		filters=filters or {},
		order_by="modified desc",
		column_field="status",
		title_field="title",
		view={"view_type": "kanban"},
		default_filters={"overdue": 1},
	)
	return {column["column"]["name"]: {row["name"] for row in column["data"]} for column in result["data"]}


def set_quick_entry_layout_without_remind_me():
	name = "CRM Task-Quick Entry"
	if not frappe.db.exists("CRM Fields Layout", name):
		frappe.get_doc(
			{"doctype": "CRM Fields Layout", "dt": "CRM Task", "type": "Quick Entry", "layout": "[]"}
		).insert(ignore_permissions=True)
	layout = json.loads(frappe.db.get_value("CRM Fields Layout", name, "layout") or "[]")
	columns = list(iter_columns(layout))
	for column in columns:
		if "remind_me" in column["fields"]:
			column["fields"].remove("remind_me")
	if not any("due_date" in column["fields"] for column in columns):
		layout = [{"name": "s", "columns": [{"name": "c", "fields": ["priority", "due_date"]}]}]
	frappe.db.set_value("CRM Fields Layout", name, "layout", json.dumps(layout))


def set_old_default_dashboard():
	create_default_manager_dashboard()
	layout = [
		item for item in json.loads(default_manager_dashboard_layout()) if item["name"] != "overdue_tasks"
	]
	for item in layout:
		if item["name"] == "spacer":
			item["layout"].update({"x": 8, "w": 12})
	frappe.db.set_value("CRM Dashboard", "Manager Dashboard", "layout", json.dumps(layout))


def iter_columns(layout):
	for item in layout:
		yield from item.get("columns", [])
		yield from iter_columns(item.get("sections", []))


def snapshot():
	settings = frappe.db.get_singles_dict("FCRM Settings")
	return {
		"settings": {
			"enable_task_reminders": str(settings.get("enable_task_reminders")),
			"default_task_reminder": settings.get("default_task_reminder"),
		},
		"quick_entry": frappe.db.get_value("CRM Fields Layout", "CRM Task-Quick Entry", "layout"),
		"dashboard": frappe.db.get_value("CRM Dashboard", "Manager Dashboard", "layout"),
	}
