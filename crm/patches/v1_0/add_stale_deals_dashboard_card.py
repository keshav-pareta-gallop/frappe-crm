import json

import frappe

CARD_WIDTH = 4
CARD_HEIGHT = 3


def execute():
	if not frappe.db.exists("CRM Dashboard", "Manager Dashboard"):
		return

	layout = json.loads(frappe.db.get_value("CRM Dashboard", "Manager Dashboard", "layout") or "[]")
	new_layout = add_stale_deals_card(layout)
	if new_layout is None:
		return

	frappe.db.set_value("CRM Dashboard", "Manager Dashboard", "layout", json.dumps(new_layout))


def add_stale_deals_card(layout):
	"""
	Returns the layout with the stale deals card added, or None if the card is already there.
	The card takes the left part of the spacer when there is room, otherwise it goes at the bottom.
	"""
	if any(item.get("name") == "stale_deals" for item in layout):
		return None

	spacer = next(
		(
			item
			for item in layout
			if item.get("name") == "spacer" and (item.get("layout") or {}).get("w", 0) >= CARD_WIDTH
		),
		None,
	)

	if spacer:
		spacer_layout = spacer["layout"]
		card = make_card(spacer_layout.get("x", 0), spacer_layout.get("y", 0))
		spacer_layout["x"] = spacer_layout.get("x", 0) + CARD_WIDTH
		spacer_layout["w"] -= CARD_WIDTH
		index = layout.index(spacer)
		if spacer_layout["w"] == 0:
			layout.pop(index)
		layout.insert(index, card)
	else:
		bottom = max(
			(
				(item.get("layout") or {}).get("y", 0) + (item.get("layout") or {}).get("h", 0)
				for item in layout
			),
			default=0,
		)
		layout.append(make_card(0, bottom))

	return layout


def make_card(x, y):
	return {
		"name": "stale_deals",
		"type": "number_chart",
		"tooltip": "Open deals with no note, task, call, comment or status change in the last 14 days",
		"layout": {"x": x, "y": y, "w": CARD_WIDTH, "h": CARD_HEIGHT, "i": "stale_deals"},
	}
