"""Integration tests with the chart of an existing test company. All changes are rolled back."""

import unittest
from datetime import timedelta

import frappe
from frappe.utils import getdate

from malta_compliance.setup import sales_defaults as defaults
from malta_compliance.vat import registration


class TestSalesDefaults(unittest.TestCase):
	def setUp(self):
		self.addCleanup(frappe.db.rollback)
		company = frappe.db.get_value(registration.DOCTYPE, {}, "company")
		if not company:
			self.skipTest("A test company with a VAT registration is required")
		self.company = company
		self.doc = registration.get(company)
		self.filters = {"company": company, "is_default": 1}
		frappe.db.set_value(defaults.TEMPLATE, self.filters, "is_default", 0)

	def apply(self, article, activity="Other activities"):
		self.doc.activity = activity
		self.doc.registrations = [frappe._dict(article=article, from_date=None, to_date=None)]
		defaults.sync(self.doc)
		defaults.sync(self.doc)
		return frappe.get_all(defaults.TEMPLATE, self.filters, pluck="tax_category")

	def test_article_changes_and_repeat_setup(self):
		self.assertEqual(self.apply(registration.ARTICLE_10), [defaults.STANDARD])
		self.assertEqual(self.apply(registration.ARTICLE_11), [defaults.SERVICES])
		for title in (defaults.SERVICES, defaults.GOODS):
			name = defaults.enabled_template(self.company, title)
			self.assertTrue(name)
			self.assertEqual(frappe.get_doc(defaults.TEMPLATE, name).taxes, [])
		self.assertEqual(self.apply(registration.ARTICLE_10), [defaults.STANDARD])
		self.assertEqual(self.apply(registration.ARTICLE_12), [])

	def test_goods_and_future_registration(self):
		self.assertEqual(self.apply(registration.ARTICLE_11, "Supply of goods"), [defaults.GOODS])
		self.doc.registrations[0].to_date = getdate()
		self.doc.registrations.append(
			frappe._dict(
				article=registration.ARTICLE_10, from_date=getdate() + timedelta(days=1), to_date=None
			)
		)
		defaults.sync(self.doc)
		self.assertEqual(
			frappe.get_all(defaults.TEMPLATE, self.filters, pluck="tax_category"), [defaults.GOODS]
		)

	def test_disabled_templates_and_removed_registrations(self):
		self.assertEqual(self.apply(registration.ARTICLE_10), [defaults.STANDARD])
		self.assertEqual(self.apply(registration.ARTICLE_11), [defaults.SERVICES])
		name = defaults.enabled_template(self.company, defaults.STANDARD)
		frappe.db.set_value(defaults.TEMPLATE, name, "disabled", 1)
		self.assertEqual(self.apply(registration.ARTICLE_10), [])
		self.assertEqual(self.apply(registration.ARTICLE_11), [defaults.SERVICES])
		defaults.sync(self.doc, "on_trash")
		self.assertFalse(frappe.db.exists(defaults.TEMPLATE, self.filters))

	def test_existing_custom_default_is_preserved(self):
		template = frappe.get_doc(
			{
				"doctype": defaults.TEMPLATE,
				"company": self.company,
				"title": "Custom sales default",
				"is_default": 1,
			}
		).insert(ignore_permissions=True)
		self.apply(registration.ARTICLE_11)
		self.assertEqual(frappe.db.get_value(defaults.TEMPLATE, self.filters, "name"), template.name)
