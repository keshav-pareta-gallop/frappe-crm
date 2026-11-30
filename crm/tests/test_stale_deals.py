# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and Contributors
# See license.txt

import copy
import importlib
import json
import unittest

import frappe

from crm.tests import CRMTestCase

BACKDATE_DAYS = 20


class TestStaleDeals(CRMTestCase):
	"""Stale deals dashboard card and its drill-down endpoint (crm.api.dashboard)."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		# Imported here so the DB-free patch tests below can run without a full frappe install.
		cls.dashboard = importlib.import_module("crm.api.dashboard")

	def setUp(self):
		frappe.set_user("Administrator")
		from crm.install import add_default_deal_statuses, add_default_lost_reasons

		add_default_deal_statuses()
		add_default_lost_reasons()

		# Unique owners isolate this test's deals from any other deal in the site.
		self.owner_a = create_test_user("stale-a")
		self.owner_b = create_test_user("stale-b")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def stale_names(self, user):
		return set(self.dashboard.get_stale_deal_names(user=user))

	def test_stale_open_deal_is_counted(self):
		deal = create_backdated_deal(self.owner_a, "Qualification")

		result = self.dashboard.get_stale_deals(None, None, self.owner_a)

		self.assertEqual(result["title"], "Stale deals")
		self.assertEqual(result["tooltip"], "Open deals with no activity in the last 14 days")
		self.assertNotIn("delta", result)
		self.assertEqual(result["value"], 1)
		self.assertEqual(self.stale_names(self.owner_a), {deal})

	def test_ongoing_status_counts_as_open(self):
		deal = create_backdated_deal(self.owner_a, "Negotiation")

		self.assertEqual(self.stale_names(self.owner_a), {deal})

	def test_recently_active_deal_is_not_counted(self):
		stale = create_backdated_deal(self.owner_a, "Qualification")
		active = create_backdated_deal(self.owner_a, "Qualification")
		frappe.get_doc(
			{
				"doctype": "FCRM Note",
				"title": "Follow up",
				"content": "Called the customer",
				"reference_doctype": "CRM Deal",
				"reference_docname": active,
			}
		).insert(ignore_permissions=True)

		self.assertEqual(self.stale_names(self.owner_a), {stale})
		self.assertEqual(self.dashboard.get_stale_deals(None, None, self.owner_a)["value"], 1)

	def test_recent_status_change_is_activity(self):
		deal = create_backdated_deal(self.owner_a, "Qualification")
		self.assertEqual(self.stale_names(self.owner_a), {deal})

		doc = frappe.get_doc("CRM Deal", deal)
		doc.status = "Negotiation"
		doc.save(ignore_permissions=True)

		self.assertEqual(self.stale_names(self.owner_a), set())

	def test_recent_task_call_log_and_comment_are_activity(self):
		stale = create_backdated_deal(self.owner_a, "Qualification")
		with_task = create_backdated_deal(self.owner_a, "Qualification")
		with_call = create_backdated_deal(self.owner_a, "Qualification")
		with_comment = create_backdated_deal(self.owner_a, "Qualification")

		frappe.get_doc(
			{
				"doctype": "CRM Task",
				"title": "Send proposal",
				"reference_doctype": "CRM Deal",
				"reference_docname": with_task,
			}
		).insert(ignore_permissions=True)
		frappe.get_doc(
			{
				"doctype": "CRM Call Log",
				"id": frappe.generate_hash(length=12),
				"type": "Outgoing",
				"status": "Completed",
				"telephony_medium": "Manual",
				"from": "+10000000001",
				"to": "+10000000002",
				"reference_doctype": "CRM Deal",
				"reference_docname": with_call,
			}
		).insert(ignore_permissions=True)
		frappe.get_doc("CRM Deal", with_comment).add_comment("Comment", "Checking in")

		self.assertEqual(self.stale_names(self.owner_a), {stale})

	def test_system_comment_is_not_activity(self):
		deal = create_backdated_deal(self.owner_a, "Qualification")
		frappe.get_doc("CRM Deal", deal).add_comment("Info", "System note")

		self.assertEqual(self.stale_names(self.owner_a), {deal})

	def test_old_task_edited_recently_is_activity(self):
		deal = create_backdated_deal(self.owner_a, "Qualification")
		task = frappe.get_doc(
			{
				"doctype": "CRM Task",
				"title": "Old task",
				"reference_doctype": "CRM Deal",
				"reference_docname": deal,
			}
		).insert(ignore_permissions=True)
		old = frappe.utils.add_days(frappe.utils.now_datetime(), -BACKDATE_DAYS)
		frappe.db.set_value("CRM Task", task.name, {"creation": old, "modified": old}, update_modified=False)
		self.assertEqual(self.stale_names(self.owner_a), {deal})

		# Completing (editing) the task now makes the deal active again.
		task.reload()
		task.status = "Done"
		task.save(ignore_permissions=True)

		self.assertEqual(self.stale_names(self.owner_a), set())

	def test_won_and_lost_deals_are_excluded(self):
		open_deal = create_backdated_deal(self.owner_a, "Qualification")
		won = create_backdated_deal(self.owner_a, "Won")
		lost = create_backdated_deal(self.owner_a, "Lost", lost_reason="Pricing")

		names = self.stale_names(self.owner_a)

		self.assertEqual(names, {open_deal})
		self.assertNotIn(won, names)
		self.assertNotIn(lost, names)
		self.assertEqual(self.dashboard.get_stale_deals(None, None, self.owner_a)["value"], 1)

	def test_new_deal_is_not_stale(self):
		frappe.get_doc({"doctype": "CRM Deal", "status": "Qualification", "deal_owner": self.owner_a}).insert(
			ignore_permissions=True
		)

		self.assertEqual(self.dashboard.get_stale_deals(None, None, self.owner_a)["value"], 0)
		self.assertEqual(self.stale_names(self.owner_a), set())

	def test_names_match_count_and_user_filter(self):
		a1 = create_backdated_deal(self.owner_a, "Qualification")
		a2 = create_backdated_deal(self.owner_a, "Proposal/Quotation")
		b1 = create_backdated_deal(self.owner_b, "Qualification")
		create_backdated_deal(self.owner_b, "Won")

		names_a = self.stale_names(self.owner_a)
		names_b = self.stale_names(self.owner_b)

		self.assertEqual(names_a, {a1, a2})
		self.assertEqual(names_b, {b1})
		self.assertEqual(self.dashboard.get_stale_deals(None, None, self.owner_a)["value"], len(names_a))
		self.assertEqual(self.dashboard.get_stale_deals(None, None, self.owner_b)["value"], len(names_b))

		# Without a user filter every owner's stale deals are included, and the list equals the count.
		all_names = self.dashboard.get_stale_deal_names()
		self.assertEqual(len(all_names), len(set(all_names)))
		self.assertTrue({a1, a2, b1} <= set(all_names))
		self.assertEqual(self.dashboard.get_stale_deals(None, None, None)["value"], len(all_names))

	def test_date_range_is_ignored(self):
		create_backdated_deal(self.owner_a, "Qualification")

		ranged = self.dashboard.get_stale_deals("2000-01-01", "2000-01-31", self.owner_a)

		self.assertEqual(ranged["value"], 1)

	def test_get_dashboard_includes_stale_deals_card(self):
		from crm.fcrm.doctype.crm_dashboard.crm_dashboard import create_default_manager_dashboard

		# Make sure the dashboard exists with the default layout, so get_dashboard does not commit.
		create_default_manager_dashboard(force=True)
		create_backdated_deal(self.owner_a, "Qualification")

		layout = self.dashboard.get_dashboard(user=self.owner_a)
		item = next((i for i in layout if i["name"] == "stale_deals"), None)

		self.assertIsNotNone(item)
		self.assertEqual(item["type"], "number_chart")
		self.assertEqual(item["data"]["title"], "Stale deals")
		self.assertEqual(item["data"]["value"], 1)

	def test_sales_user_only_sees_own_stale_deals(self):
		a1 = create_backdated_deal(self.owner_a, "Qualification")
		create_backdated_deal(self.owner_b, "Qualification")

		frappe.set_user(self.owner_a)
		# The user argument is forced to the session user for plain Sales Users.
		names = set(self.dashboard.get_stale_deal_names(user=self.owner_b))

		self.assertEqual(names, {a1})


class TestAddStaleDealsPatch(unittest.TestCase):
	"""Pure layout logic of crm.patches.v1_0.add_stale_deals_to_dashboard (no database)."""

	def setUp(self):
		from crm.fcrm.doctype.crm_dashboard.crm_dashboard import default_manager_dashboard_layout
		from crm.patches.v1_0.add_stale_deals_to_dashboard import add_stale_deals

		self.add_stale_deals = add_stale_deals
		self.new_default = json.loads(default_manager_dashboard_layout())
		# The default layout before this story: no stale_deals card, spacer at x8 w12.
		self.old_default = [copy.deepcopy(i) for i in self.new_default if i["name"] != "stale_deals"]
		spacer = next(i for i in self.old_default if i["name"] == "spacer")
		spacer["layout"].update({"x": 8, "w": 12})

	def test_old_default_becomes_new_default(self):
		self.assertEqual(self.add_stale_deals(copy.deepcopy(self.old_default)), self.new_default)

	def test_is_idempotent(self):
		patched = self.add_stale_deals(copy.deepcopy(self.old_default))
		self.assertIsNone(self.add_stale_deals(patched))
		self.assertIsNone(self.add_stale_deals(copy.deepcopy(self.new_default)))

	def test_other_items_untouched(self):
		patched = self.add_stale_deals(copy.deepcopy(self.old_default))
		untouched = [i for i in self.old_default if i["name"] != "spacer"]
		self.assertEqual([i for i in patched if i["name"] not in ("spacer", "stale_deals")], untouched)

	def test_without_spacer_card_goes_to_next_free_row(self):
		layout = [copy.deepcopy(i) for i in self.old_default if i["name"] != "spacer"]
		next_row = max(i["layout"]["y"] + i["layout"]["h"] for i in layout)

		patched = self.add_stale_deals(copy.deepcopy(layout))

		self.assertEqual(patched[:-1], layout)
		card = patched[-1]
		self.assertEqual(card["name"], "stale_deals")
		self.assertEqual(card["type"], "number_chart")
		self.assertEqual(card["layout"], {"x": 0, "y": next_row, "w": 4, "h": 3, "i": "stale_deals"})

	def test_narrow_spacer_is_replaced(self):
		spacer_layout = {"x": 8, "y": 2, "w": 4, "h": 3, "i": "spacer"}
		layout = [{"name": "spacer", "type": "spacer", "layout": spacer_layout}]

		patched = self.add_stale_deals(layout)

		self.assertEqual([i["name"] for i in patched], ["stale_deals"])
		self.assertEqual(patched[0]["layout"], {"x": 8, "y": 2, "w": 4, "h": 3, "i": "stale_deals"})

	def test_empty_layout(self):
		patched = self.add_stale_deals([])
		self.assertEqual(patched[0]["layout"], {"x": 0, "y": 0, "w": 4, "h": 3, "i": "stale_deals"})


def create_test_user(prefix):
	email = f"{prefix}-{frappe.generate_hash(length=8)}@example.com"
	frappe.get_doc(
		{
			"doctype": "User",
			"email": email,
			"first_name": prefix,
			"send_welcome_email": 0,
			"user_type": "System User",
			"roles": [{"role": "Sales User"}],
		}
	).insert(ignore_permissions=True)
	return email


def create_backdated_deal(owner, status, **kwargs):
	"""Insert a deal and move it and every activity it auto-created BACKDATE_DAYS into the past."""
	deal = frappe.get_doc(
		{"doctype": "CRM Deal", "status": status, "deal_owner": owner, **kwargs}
	).insert(ignore_permissions=True)
	old = frappe.utils.add_days(frappe.utils.now_datetime(), -BACKDATE_DAYS)

	frappe.db.set_value("CRM Deal", deal.name, {"creation": old, "modified": old}, update_modified=False)
	# The status log row added on insert has from_date = now, which would count as activity.
	frappe.db.sql(
		"update `tabCRM Status Change Log` set from_date = %s where parenttype = 'CRM Deal' and parent = %s",
		(old, deal.name),
	)
	for doctype in ("FCRM Note", "CRM Task", "CRM Call Log"):
		for name in frappe.get_all(
			doctype, {"reference_doctype": "CRM Deal", "reference_docname": deal.name}, pluck="name"
		):
			frappe.db.set_value(doctype, name, {"creation": old, "modified": old}, update_modified=False)
	comments = frappe.get_all(
		"Comment", {"reference_doctype": "CRM Deal", "reference_name": deal.name}, pluck="name"
	)
	for name in comments:
		frappe.db.set_value("Comment", name, {"creation": old, "modified": old}, update_modified=False)

	return deal.name
