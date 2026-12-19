"""Integration tests of the Maltese rates on a test site (docs/vat.md, "Rates" and "Lines at several rates"): the
Item Tax Templates "Malta VAT <rate>%", the switch of ERPNext's automatic tax rows, and invoices whose lines carry
two rates in "VAT Return Malta". One company registered under Article 10; its invoices are booked once per site, each
carrying a tag in its remark. All figures are invented.

Run: bench --site <test site> run-tests --module malta_compliance.tests.test_vat_rates_books
"""

import unittest

import frappe

from malta_compliance.malta_compliance.report.vat_return_malta import vat_return_malta
from malta_compliance.setup.company import SERVICE_ITEM, setup_company
from malta_compliance.setup.vat import AUTO_ADD, ITEM_TAX_TITLE, account
from malta_compliance.tests.test_vat_registration import ensure_party
from malta_compliance.vat import books, return_form
from malta_compliance.vat.categories import (
	CATEGORIES,
	ITEM_TAX_ACCOUNTS,
	ITEM_TAX_RATES,
	TEMPLATE_ACCOUNTS,
	TEMPLATE_RATE,
)

CUSTOMER = "MC Test Customer"
SUPPLIER = "MC Test Supplier"
YEARS = [2030]
DATE = "2030-02-01"
OVERHEADS = "VAT Box 31/37 Malta services and overheads 18%"
MALTA_18 = "VAT Box 18/23 Malta 18%"
EU_GOODS = "VAT Box 3/6 9/13 EU goods for resale reverse charge"
TAX_FIELDS = {
	"Sales Invoice": ("charge_type", "account_head", "rate", "description", "cost_center"),
	"Purchase Invoice": (
		"category",
		"add_deduct_tax",
		"charge_type",
		"account_head",
		"rate",
		"description",
		"cost_center",
	),
}


def invoice(doctype: str, tag: str, company: str, category: str, lines: list[tuple[float, int]]) -> str:
	"""Submitted invoice with the rows of the category's tax template and one item row per (amount, rate) of
	`lines`, a line at another rate than the template's carrying the Item Tax Template of its rate; unless an invoice
	with the tag exists."""
	remark = f"MC rates test {tag}"
	existing = frappe.db.get_value(doctype, {"remarks": remark, "docstatus": 1})
	if existing:
		return existing
	sale = doctype == "Sales Invoice"
	abbr = frappe.get_cached_value("Company", company, "abbr")
	template = f"{category} - {abbr}"
	items = []
	for amount, rate in lines:
		row = {"qty": 1, "rate": amount}
		if sale:
			row.update({"item_code": SERVICE_ITEM, "income_account": account(company, "4300")})
		else:
			row.update(
				{
					"item_name": tag,
					"description": tag,
					"uom": "Nos",
					"conversion_factor": 1,
					"expense_account": account(company, "5100"),
				}
			)
		if rate != TEMPLATE_RATE[category]:
			row["item_tax_template"] = f"{ITEM_TAX_TITLE.format(rate=rate)} - {abbr}"
		items.append(row)
	doc = frappe.get_doc(
		{
			"doctype": doctype,
			"company": company,
			("customer" if sale else "supplier"): CUSTOMER if sale else SUPPLIER,
			"posting_date": DATE,
			"set_posting_time": 1,
			"due_date": DATE,
			"tax_category": category,
			"remarks": remark,
			"items": items,
			"taxes_and_charges": template,
		}
	)
	for row in frappe.get_doc(f"{'Sales' if sale else 'Purchase'} Taxes and Charges Template", template).taxes:
		doc.append("taxes", {field: row.get(field) for field in TAX_FIELDS[doctype]})
	doc.insert()
	doc.submit()
	return doc.name


def by_key(rows: list[dict]) -> dict[str, dict]:
	return {row["key"]: row for row in rows if row.get("key")}


class TestVatRatesBooks(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		frappe.set_user("Administrator")
		cls.setup = setup_company(
			company_name="MC Test Rates",
			abbr="VRT",
			vat_article=10,
			tax_id="MT55667788",
			fiscal_years=YEARS,
			vat_registered_from="2030-01-01",
		)
		cls.company = cls.setup["company"]
		ensure_party("Customer", CUSTOMER)
		ensure_party("Supplier", SUPPLIER)
		cls.purchase = invoice("Purchase Invoice", "overheads", cls.company, OVERHEADS, [(100, 18), (50, 7)])
		cls.sale = invoice("Sales Invoice", "sale", cls.company, MALTA_18, [(200, 18), (40, 5)])
		cls.goods = invoice("Purchase Invoice", "eu goods", cls.company, EU_GOODS, [(300, 18), (80, 5)])

	def setUp(self):
		frappe.set_user("Administrator")

	def test_1_setup(self):
		abbr = "VRT"
		expected_accounts = {account(self.company, TEMPLATE_ACCOUNTS[key]) for key in ITEM_TAX_ACCOUNTS}
		for rate in ITEM_TAX_RATES:
			template = frappe.get_doc("Item Tax Template", f"{ITEM_TAX_TITLE.format(rate=rate)} - {abbr}")
			self.assertEqual({row.tax_type for row in template.taxes}, expected_accounts, template.name)
			self.assertTrue(all(row.tax_rate == rate for row in template.taxes), template.name)
		self.assertEqual(frappe.db.get_single_value("Accounts Settings", AUTO_ADD), 0)
		for title, direction, _targets, rows in CATEGORIES:
			if rows:
				doctype = f"{direction} Taxes and Charges Template"
				self.assertTrue(frappe.db.exists(doctype, f"{title} - {abbr}"), title)

	def test_2_vat_of_the_lines(self):
		purchase = frappe.get_doc("Purchase Invoice", self.purchase)
		self.assertEqual(len(purchase.taxes), 1)
		self.assertEqual(purchase.taxes[0].base_tax_amount_after_discount_amount, 21.5)
		sale = frappe.get_doc("Sales Invoice", self.sale)
		self.assertEqual(len(sale.taxes), 1)
		self.assertEqual(sale.taxes[0].base_tax_amount_after_discount_amount, 38)
		goods = frappe.get_doc("Purchase Invoice", self.goods)
		self.assertEqual(len(goods.taxes), 2)
		self.assertEqual([row.base_tax_amount_after_discount_amount for row in goods.taxes], [58, 58])

	def test_3_lines_by_rate(self):
		data = books.vat_return(self.company, *return_form.period_dates(2030, "Jan-Mar"))
		entries = {
			key: [(invoice.name, base, booked) for invoice, base, booked in data.result.entries.get(key, [])]
			for key in ("31", "31a", "18_taxable", "19", "9_rc18", "9_rc5")
		}
		self.assertEqual(
			entries,
			{
				"31": [(self.purchase, 10_000, 1_800)],
				"31a": [(self.purchase, 5_000, 350)],
				"18_taxable": [(self.sale, 20_000, 3_600)],
				"19": [(self.sale, 4_000, 200)],
				"9_rc18": [(self.goods, 30_000, 5_400)],
				"9_rc5": [(self.goods, 8_000, 400)],
			},
		)
		self.assertEqual(data.result.notes, [])
		self.assertEqual(data.differences, [])

	def test_4_vat_return(self):
		_columns, rows, note = vat_return_malta.execute(
			{"company": self.company, "year": 2030, "period": "Jan-Mar"}
		)
		lines = by_key(rows)
		expected = {
			"31": (100, 18),
			"31a": (50, 3.5),
			"18_taxable": (200, 36),
			"19": (40, 2),
			"9_rc18": (300, 54),
			"9_rc5": (80, 4),
			"3_ic": (380, 58),
			"17": (0, 0),
			"33": (150, 21.5),
			"42": (0, 16.5),
		}
		for key, (base, tax) in expected.items():
			self.assertEqual((lines[key].get("base") or 0, lines[key].get("tax") or 0), (base, tax), key)
		self.assertNotIn("not counted", note)
		self.assertIn("moved by the counted invoices only", note)
