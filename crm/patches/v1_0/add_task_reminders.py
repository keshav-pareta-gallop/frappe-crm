import json

import frappe

TASK_QUICK_ENTRY = "CRM Task-Quick Entry"
MANAGER_DASHBOARD = "Manager Dashboard"

SETTINGS_DEFAULTS = {
	"enable_task_reminders": "1",
	"default_task_reminder": "1 hour before",
}

OVERDUE_TASKS_ITEM = {
	"name": "overdue_tasks",
	"type": "number_chart",
	"tooltip": "Tasks past their due date that are not Done or Canceled",
}

DEFAULT_SPACER = {"x": 8, "y": 2, "w": 12}


def execute():
	"""Backfill task reminder settings, the Task quick-entry field and the Overdue tasks
	dashboard card for existing sites. Idempotent, and never touches CRM Task rows."""
	set_settings_defaults()
	add_remind_before_to_quick_entry()
	add_overdue_tasks_to_dashboard()


def set_settings_defaults():
	# Defaults on a Single doctype are not applied to existing sites, so set them
	# only where no value has been stored yet.
	singles = frappe.qb.DocType("Singles")
	for fieldname, value in SETTINGS_DEFAULTS.items():
		stored = (
			frappe.qb.from_(singles)
			.select(singles.value)
			.where((singles.doctype == "FCRM Settings") & (singles.field == fieldname))
			.run()
		)
		if stored and stored[0][0] is not None:
			continue
		frappe.db.set_single_value("FCRM Settings", fieldname, value, update_modified=False)


def _iter_columns(layout):
	"""Yield every column of a fields layout, for both the tab-based format
	([{sections: [{columns: [...]}]}]) and the older section-based format."""
	for item in layout or []:
		if not isinstance(item, dict):
			continue
		if "sections" in item:
			yield from _iter_columns(item.get("sections"))
		for column in item.get("columns") or []:
			if isinstance(column, dict):
				yield column


def add_remind_before_to_quick_entry():
	if not frappe.db.exists("CRM Fields Layout", TASK_QUICK_ENTRY):
		return

	raw = frappe.db.get_value("CRM Fields Layout", TASK_QUICK_ENTRY, "layout")
	if not raw:
		return

	layout = json.loads(raw)
	columns = list(_iter_columns(layout))

	if any("remind_before" in (column.get("fields") or []) for column in columns):
		return

	for column in columns:
		fields = column.get("fields") or []
		if "due_date" in fields:
			fields.insert(fields.index("due_date") + 1, "remind_before")
			column["fields"] = fields
			frappe.db.set_value("CRM Fields Layout", TASK_QUICK_ENTRY, "layout", json.dumps(layout))
			return
	# due_date was removed from the layout by the site: leave the customization alone.


def add_overdue_tasks_to_dashboard():
	if not frappe.db.exists("CRM Dashboard", MANAGER_DASHBOARD):
		# Created later from default_manager_dashboard_layout(), which already has the card.
		return

	raw = frappe.db.get_value("CRM Dashboard", MANAGER_DASHBOARD, "layout")
	layout = json.loads(raw) if raw else []
	if not isinstance(layout, list):
		return

	if any(isinstance(item, dict) and item.get("name") == "overdue_tasks" for item in layout):
		return

	spacer = next(
		(
			item
			for item in layout
			if isinstance(item, dict)
			and item.get("name") == "spacer"
			and all((item.get("layout") or {}).get(k) == v for k, v in DEFAULT_SPACER.items())
		),
		None,
	)

	if spacer:
		h = spacer["layout"].get("h", 3)
		card_layout = {"x": 8, "y": 2, "w": 4, "h": h}
		spacer["layout"]["x"] = 12
		spacer["layout"]["w"] = 8
	else:
		bottom = max(
			(
				(item.get("layout") or {}).get("y", 0) + (item.get("layout") or {}).get("h", 0)
				for item in layout
				if isinstance(item, dict)
			),
			default=0,
		)
		card_layout = {"x": 0, "y": bottom, "w": 4, "h": 3}

	card_layout["i"] = "overdue_tasks"
	layout.append({**OVERDUE_TASKS_ITEM, "layout": card_layout})

	frappe.db.set_value(
		"CRM Dashboard", MANAGER_DASHBOARD, "layout", json.dumps(layout), update_modified=False
	)
