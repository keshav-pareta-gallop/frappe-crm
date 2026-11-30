import frappe
from frappe.utils import add_to_date, now_datetime

from crm.api.dashboard import STALE_DEAL_DAYS, get_chart, get_stale_deal_names, get_stale_deals
from crm.install import add_default_deal_statuses
from crm.tests import CRMTestCase as FrappeTestCase

OWNER_A = "stale.owner.a@example.com"
OWNER_B = "stale.owner.b@example.com"


class TestDashboardStaleDeals(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		if not frappe.db.exists("CRM Deal Status", {"type": "Won"}) or not frappe.db.exists(
			"CRM Deal Status", {"type": "Lost"}
		):
			add_default_deal_statuses()
		frappe.db.set_single_value("FCRM Settings", "enable_forecasting", 0)

		self.open_status = frappe.db.get_value(
			"CRM Deal Status", {"type": ["not in", ["Won", "Lost"]]}, "name", order_by="position asc"
		)
		self.won_status = frappe.db.get_value("CRM Deal Status", {"type": "Won"}, "name")
		self.lost_status = frappe.db.get_value("CRM Deal Status", {"type": "Lost"}, "name")

		for email in (OWNER_A, OWNER_B):
			create_sales_user(email)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def make_deal(self, owner=OWNER_A, days_old=30, status=None):
		"""Create an open deal and backdate it, including the status change log row written on insert."""
		deal = frappe.get_doc(
			{"doctype": "CRM Deal", "status": self.open_status, "deal_owner": owner}
		).insert(ignore_permissions=True)
		if days_old:
			backdate_deal(deal.name, days_old)
		if status:
			# set directly so Won/Lost validations (lost reason, closed date) don't get in the way
			frappe.db.set_value("CRM Deal", deal.name, "status", status, update_modified=False)
		return deal.name

	def stale_count(self, user):
		return get_stale_deals(None, None, user)["value"]

	def test_stale_open_deal_is_counted(self):
		deal = self.make_deal()

		self.assertEqual(self.stale_count(OWNER_A), 1)
		self.assertEqual(get_stale_deal_names(OWNER_A), [deal])

	def test_card_shape(self):
		self.make_deal()

		data = get_stale_deals(None, None, OWNER_A)
		self.assertEqual(data["title"], "Stale deals")
		self.assertNotIn("delta", data)
		self.assertEqual(data["route"]["name"], "Deals")
		self.assertEqual(data["route"]["query"]["stale"], 1)
		self.assertEqual(data["route"]["query"]["user"], OWNER_A)

		# no user: the route carries no user and the date range is ignored
		data = get_stale_deals("2020-01-01", "2020-01-31", None)
		self.assertNotIn("user", data["route"]["query"])
		self.assertGreaterEqual(data["value"], 1)

	def test_card_is_served_through_get_chart(self):
		self.make_deal()

		data = get_chart("stale_deals", "number_chart", user=OWNER_A)
		self.assertEqual(data["title"], "Stale deals")
		self.assertEqual(data["value"], 1)

	def test_recent_note_excludes_deal(self):
		deal = self.make_deal()
		frappe.get_doc(
			{
				"doctype": "FCRM Note",
				"title": "Follow up",
				"reference_doctype": "CRM Deal",
				"reference_docname": deal,
			}
		).insert(ignore_permissions=True)

		self.assertEqual(self.stale_count(OWNER_A), 0)
		self.assertNotIn(deal, get_stale_deal_names(OWNER_A))

	def test_old_note_does_not_exclude_deal(self):
		deal = self.make_deal()
		note = frappe.get_doc(
			{
				"doctype": "FCRM Note",
				"title": "Old note",
				"reference_doctype": "CRM Deal",
				"reference_docname": deal,
			}
		).insert(ignore_permissions=True)
		frappe.db.set_value("FCRM Note", note.name, "creation", days_ago(20), update_modified=False)

		self.assertEqual(get_stale_deal_names(OWNER_A), [deal])

	def test_recent_task_excludes_deal(self):
		deal = self.make_deal()
		frappe.get_doc(
			{
				"doctype": "CRM Task",
				"title": "Call back",
				"reference_doctype": "CRM Deal",
				"reference_docname": deal,
			}
		).insert(ignore_permissions=True)

		self.assertEqual(self.stale_count(OWNER_A), 0)

	def test_recent_call_log_excludes_deal(self):
		deal = self.make_deal()
		frappe.get_doc(
			{
				"doctype": "CRM Call Log",
				"from": "+10000000001",
				"to": "+10000000002",
				"type": "Outgoing",
				"status": "Completed",
				"reference_doctype": "CRM Deal",
				"reference_docname": deal,
			}
		).insert(ignore_permissions=True)

		self.assertEqual(self.stale_count(OWNER_A), 0)

	def test_recent_comment_excludes_deal(self):
		deal = self.make_deal()
		frappe.get_doc("CRM Deal", deal).add_comment("Comment", "Checking in")

		self.assertEqual(self.stale_count(OWNER_A), 0)

	def test_non_comment_activity_does_not_exclude_deal(self):
		deal = self.make_deal()
		frappe.get_doc("CRM Deal", deal).add_comment("Info", "System info")

		self.assertEqual(get_stale_deal_names(OWNER_A), [deal])

	def test_recent_status_change_excludes_deal(self):
		deal = self.make_deal()
		other_open_status = frappe.db.get_value(
			"CRM Deal Status",
			{"type": ["not in", ["Won", "Lost"]], "name": ["!=", self.open_status]},
			"name",
		)
		doc = frappe.get_doc("CRM Deal", deal)
		doc.status = other_open_status
		doc.save(ignore_permissions=True)

		self.assertEqual(self.stale_count(OWNER_A), 0)

	def test_recent_deal_without_activity_is_not_stale(self):
		self.make_deal(days_old=0)
		self.make_deal(days_old=STALE_DEAL_DAYS - 1)

		self.assertEqual(self.stale_count(OWNER_A), 0)

	def test_won_and_lost_deals_are_excluded(self):
		self.make_deal(status=self.won_status)
		self.make_deal(status=self.lost_status)

		self.assertEqual(self.stale_count(OWNER_A), 0)
		self.assertEqual(get_stale_deal_names(OWNER_A), [])

	def test_user_filter(self):
		deal_a = self.make_deal(owner=OWNER_A)
		deal_b = self.make_deal(owner=OWNER_B)

		self.assertEqual(self.stale_count(OWNER_A), 1)
		self.assertEqual(self.stale_count(OWNER_B), 1)
		self.assertEqual(get_stale_deal_names(OWNER_A), [deal_a])
		self.assertEqual(get_stale_deal_names(OWNER_B), [deal_b])

		all_names = get_stale_deal_names()
		self.assertIn(deal_a, all_names)
		self.assertIn(deal_b, all_names)

	def test_names_match_count(self):
		stale = {self.make_deal(), self.make_deal(days_old=60)}
		self.make_deal(days_old=1)
		self.make_deal(status=self.won_status)
		self.make_deal(status=self.lost_status)
		noted = self.make_deal()
		frappe.get_doc(
			{
				"doctype": "FCRM Note",
				"title": "Recent",
				"reference_doctype": "CRM Deal",
				"reference_docname": noted,
			}
		).insert(ignore_permissions=True)

		names = get_stale_deal_names(OWNER_A)
		self.assertEqual(set(names), stale)
		self.assertEqual(len(names), self.stale_count(OWNER_A))
		self.assertEqual(len(get_stale_deal_names()), self.stale_count(None))

	def test_sales_user_only_sees_own_stale_deals(self):
		deal_a = self.make_deal(owner=OWNER_A)
		self.make_deal(owner=OWNER_B)

		frappe.set_user(OWNER_A)
		self.assertEqual(get_stale_deal_names(OWNER_B), [deal_a])
		self.assertEqual(get_stale_deal_names(), [deal_a])


def days_ago(days):
	return add_to_date(now_datetime(), days=-days)


def backdate_deal(name, days):
	old = days_ago(days)
	frappe.db.set_value("CRM Deal", name, "creation", old, update_modified=False)
	frappe.db.sql(
		"""
		update `tabCRM Status Change Log`
		set from_date = %s
		where parenttype = 'CRM Deal' and parent = %s
		""",
		(old, name),
	)


def create_sales_user(email):
	if frappe.db.exists("User", email):
		return
	user = frappe.get_doc(
		{
			"doctype": "User",
			"email": email,
			"first_name": email.split("@")[0],
			"send_welcome_email": 0,
			"roles": [{"role": "Sales User"}],
		}
	)
	user.insert(ignore_permissions=True)
