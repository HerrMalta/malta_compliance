"""Integration tests of the desk entry on a test site: the Dock record of the app mounted on ERPNext's rail, the
icons named by that record and by the sidebar "Malta Compliance", the VAT reports and the records Malta VAT
Registration, Malta OSS VAT Rate and Malta Recapitulative Entry in that sidebar, the entries of the tax calendar: the
start page first, the report, Malta Declaration and the settings, and the groups and labels of the sidebar. Read-only;
runs after the app is installed.

Run: bench --site <test site> run-tests --module malta_compliance.tests.test_desk
"""

import unittest

import frappe
from frappe.boot import get_app_data
from frappe.desk.doctype.dock.dock import get_app_entry_set, mounted_apps

SIDEBAR = "Malta Compliance"
ICON_HOOK = "/assets/malta_compliance/icons/module-icons.svg"
# Labels of the sidebar by group; None holds the entries above the groups.
GROUPS = {
	None: ["Home", "Tax Calendar", "Tax Payments", "Declarations"],
	"VAT": ["VAT Return", "Article 11 Declaration", "Article 12 Notices"],
	"EU Sales": [
		"Recapitulative Statement",
		"Recapitulative Entry",
		"OSS Return",
		"Place of Supply Threshold",
	],
	"Income Tax": [
		"Income Tax Computation",
		"Provisional Tax",
		"Social Security (SSC)",
		"Capital Allowances",
	],
	"Setup": ["Taxpayer", "Tax Year", "VAT Registration", "OSS VAT Rates", "Settings"],
}


class TestDesk(unittest.TestCase):
	def test_mounted_on_erpnext(self):
		self.assertEqual(mounted_apps().get("malta_compliance"), "erpnext")

	def test_entry_on_erpnext_rail(self):
		entries = [
			entry
			for entry in get_app_entry_set("erpnext")
			if entry["link_type"] == "Sidebar" and entry["link_to"] == SIDEBAR
		]
		self.assertEqual(len(entries), 1)
		self.assertEqual(entries[0]["title"], SIDEBAR)

	def test_no_apps_screen_tile(self):
		app = next(app for app in get_app_data() if app["app_name"] == "malta_compliance")
		self.assertFalse(app["on_apps_screen"])

	def test_vat_reports_in_sidebar(self):
		items = frappe.get_doc("Sidebar", SIDEBAR).items
		reports = [row.link_to for row in items if row.link_type == "Report"]
		for report in (
			"VAT Return Malta",
			"Recapitulative Statement Malta",
			"VAT Declaration Article 11 Malta",
			"VAT Article 12 Malta",
			"OSS Return Malta",
			"Place of Supply Threshold Malta",
		):
			self.assertTrue(frappe.db.exists("Report", report), report)
			self.assertIn(report, reports)
		doctypes = [row.link_to for row in items if row.link_type == "DocType"]
		self.assertIn("Malta VAT Registration", doctypes)
		self.assertIn("Malta OSS VAT Rate", doctypes)
		self.assertIn("Malta Recapitulative Entry", doctypes)

	def test_tax_calendar_in_sidebar(self):
		items = frappe.get_doc("Sidebar", SIDEBAR).items
		self.assertEqual((items[0].link_type, items[0].link_to), ("Workspace", SIDEBAR))
		links = {(row.link_type, row.link_to) for row in items}
		self.assertIn(("Report", "Tax Calendar Malta"), links)
		self.assertIn(("DocType", "Malta Declaration"), links)
		self.assertIn(("DocType", "Malta Compliance Settings"), links)
		self.assertTrue(frappe.db.exists("Workspace", SIDEBAR))

	def test_sidebar_groups(self):
		groups, closed, current = {None: []}, [], None
		for row in frappe.get_doc("Sidebar", SIDEBAR).items:
			if row.type == "Section Break":
				current = row.label
				groups[current] = []
				if row.keep_closed:
					closed.append(row.label)
				continue
			self.assertEqual(bool(row.child), current is not None, row.label)
			self.assertTrue(frappe.db.exists(row.link_type, row.link_to), row.link_to)
			groups[current].append(row.label)
		self.assertEqual(groups, GROUPS)
		self.assertEqual(list(groups), list(GROUPS))
		self.assertEqual(closed, ["Setup"])

	def test_sidebar_lists_every_report(self):
		links = [row.link_to for row in frappe.get_doc("Sidebar", SIDEBAR).items if row.link_type == "Report"]
		reports = frappe.get_all("Report", filters={"module": SIDEBAR, "is_standard": "Yes"}, pluck="name")
		self.assertEqual(sorted(links), sorted(reports))

	def test_shortcuts_of_start_page(self):
		page = frappe.get_doc("Workspace", SIDEBAR)
		blocks = [block["data"] for block in frappe.parse_json(page.content) if block["type"] == "shortcut"]
		names = [block["shortcut_name"] for block in blocks]
		self.assertEqual(names, ["Tax Calendar", "Tax Payments", "Declarations", "Settings"])
		self.assertEqual(sorted(names), sorted(row.label for row in page.shortcuts))

	def test_icons_in_sprite(self):
		self.assertIn(ICON_HOOK, frappe.get_hooks("app_include_icons", app_name="malta_compliance"))
		path = frappe.get_app_path("malta_compliance", "public", "icons", "module-icons.svg")
		with open(path, encoding="utf-8") as sprite:
			symbols = sprite.read()
		icons = [row.icon for row in frappe.get_doc("Dock", "malta_compliance").items]
		icons.append(frappe.db.get_value("Sidebar", SIDEBAR, "header_icon"))
		for icon in icons:
			self.assertIn(f'id="icon-{icon}"', symbols)
