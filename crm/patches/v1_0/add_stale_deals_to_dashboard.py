import json

import frappe

STALE_DEALS_ITEM = {
	"name": "stale_deals",
	"type": "number_chart",
	"tooltip": "Open deals with no activity in the last 14 days",
}
CARD_WIDTH = 4
CARD_HEIGHT = 3


def execute():
	if not frappe.db.exists("CRM Dashboard", "Manager Dashboard"):
		return

	layout = json.loads(frappe.db.get_value("CRM Dashboard", "Manager Dashboard", "layout") or "[]")
	new_layout = add_stale_deals(layout)
	if new_layout is None:
		return

	frappe.db.set_value("CRM Dashboard", "Manager Dashboard", "layout", json.dumps(new_layout))


def add_stale_deals(layout: list) -> list | None:
	"""
	Return the layout with the stale deals card added, or None when it is already present.
	The card takes the left part of the spacer slot when there is a spacer, otherwise it is
	appended on the next free row. No other item is changed.
	"""
	if any(item.get("name") == "stale_deals" for item in layout):
		return None

	spacer = next((item for item in layout if item.get("name") == "spacer"), None)

	if spacer:
		pos = spacer.get("layout") or {}
		x, y = pos.get("x", 0), pos.get("y", 0)
		card = {**STALE_DEALS_ITEM, "layout": _card_layout(x, y)}

		remaining_width = pos.get("w", 0) - CARD_WIDTH
		new_layout = []
		for item in layout:
			if item is spacer:
				new_layout.append(card)
				if remaining_width > 0:
					new_layout.append({**spacer, "layout": {**pos, "x": x + CARD_WIDTH, "w": remaining_width}})
			else:
				new_layout.append(item)
		return new_layout

	next_row = max(
		((item.get("layout") or {}).get("y", 0) + (item.get("layout") or {}).get("h", 0) for item in layout),
		default=0,
	)
	return [*layout, {**STALE_DEALS_ITEM, "layout": _card_layout(0, next_row)}]


def _card_layout(x: int, y: int) -> dict:
	return {"x": x, "y": y, "w": CARD_WIDTH, "h": CARD_HEIGHT, "i": "stale_deals"}
