import json

import frappe

from crm.fcrm.doctype.crm_dashboard.crm_dashboard import default_manager_dashboard_layout

OVERDUE_TASKS_CARD = "overdue_tasks"
DEFAULT_SPACER_LAYOUT = {"x": 8, "y": 2, "w": 12, "h": 3}


def execute():
	# Existing CRM Task rows are left untouched: their remind_me stays empty, so they never fire
	set_task_reminder_settings()
	add_remind_me_to_task_quick_entry()
	add_overdue_tasks_card_to_dashboard()


def set_task_reminder_settings():
	# Defaults of a single doctype are not applied on existing sites
	settings = frappe.db.get_singles_dict("FCRM Settings")
	if settings.get("enable_task_reminders") is None:
		frappe.db.set_single_value("FCRM Settings", "enable_task_reminders", 1)
	if not settings.get("default_task_reminder"):
		frappe.db.set_single_value("FCRM Settings", "default_task_reminder", "1 hour before")


def add_remind_me_to_task_quick_entry():
	name = "CRM Task-Quick Entry"
	if not frappe.db.exists("CRM Fields Layout", name):
		return

	layout = json.loads(frappe.db.get_value("CRM Fields Layout", name, "layout") or "[]")
	if insert_field_after(layout, "due_date", "remind_me"):
		frappe.db.set_value("CRM Fields Layout", name, "layout", json.dumps(layout))


def insert_field_after(layout, after: str, fieldname: str) -> bool:
	"""Insert `fieldname` after `after` in the column holding it; tabs/sections/columns layouts both work."""
	columns = list(iter_columns(layout))
	if any(fieldname in column.get("fields", []) for column in columns):
		return False

	for column in columns:
		fields = column.get("fields", [])
		if after in fields:
			fields.insert(fields.index(after) + 1, fieldname)
			return True
	return False


def iter_columns(layout):
	for item in layout:
		if "columns" in item:
			yield from item["columns"]
		if "sections" in item:
			yield from iter_columns(item["sections"])


def add_overdue_tasks_card_to_dashboard():
	name = "Manager Dashboard"
	if not frappe.db.exists("CRM Dashboard", name):
		return

	layout = json.loads(frappe.db.get_value("CRM Dashboard", name, "layout") or "[]")
	if add_overdue_tasks_card(layout):
		frappe.db.set_value("CRM Dashboard", name, "layout", json.dumps(layout))


def add_overdue_tasks_card(layout: list) -> bool:
	if any(item.get("name") == OVERDUE_TASKS_CARD for item in layout):
		return False

	card = next(
		item
		for item in json.loads(default_manager_dashboard_layout())
		if item.get("name") == OVERDUE_TASKS_CARD
	)
	spacer = next((item for item in layout if item.get("name") == "spacer"), None)

	if spacer and all(spacer["layout"].get(k) == v for k, v in DEFAULT_SPACER_LAYOUT.items()):
		# Untouched default layout: the card takes the left of the spacer slot
		spacer["layout"].update({"x": 12, "w": 8})
		layout.insert(layout.index(spacer), card)
	else:
		# Customised layout: put the card in the first free row below everything else
		card["layout"]["x"] = 0
		card["layout"]["y"] = max(
			(
				item["layout"].get("y", 0) + item["layout"].get("h", 0)
				for item in layout
				if item.get("layout")
			),
			default=0,
		)
		layout.append(card)
	return True
