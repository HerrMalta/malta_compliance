"""Integration tests of the recapitulative statement on a test site (docs/recapitulative-statement.md): the Sales
Invoice field "Triangular Trade", the checks of the record "Malta Recapitulative Entry", the report "Recapitulative
Statement Malta" and the upload files. One company registered under Article 10; its invoices and entries are booked
once per site, each carrying a tag in its remark or description. All figures and names are invented.

Run: bench --site <test site> run-tests --module malta_compliance.tests.test_recap_books
"""

import unittest

import frappe

from malta_compliance.malta_compliance.report.recapitulative_statement_malta import (
	recapitulative_statement_malta,
)
from malta_compliance.setup.company import setup_company
from malta_compliance.setup.vat import (
	DISPATCHED_FIELD,
	SUPPLY_KIND_FIELD,
	TRANSPORT_END_FIELD,
	TRIANGULAR_FIELD,
	account,
)
from malta_compliance.vat import recap_books
from malta_compliance.vat.oss_rules import GOODS, SERVICES

BOX_1 = "VAT Box 1 EU business customer liable"
ITEMS = {GOODS: "MC Test Recap Goods", SERVICES: "MC Test Recap Service"}
CUSTOMERS = {"DE": ("MC Test Recap Kunde", "DE999999999"), "AT": ("MC Test Recap Händler", "ATU99999999")}
TAX_FIELDS = ("charge_type", "account_head", "rate", "description", "cost_center")
FILTERS = {"year": 2026, "period": "Q3"}


def ensure_items() -> None:
	for kind, code in ITEMS.items():
		if frappe.db.exists("Item", code):
			continue
		frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": code,
				"item_name": code,
				"item_group": "Services",
				"stock_uom": "Nos",
				"is_stock_item": 0,
				"is_sales_item": 1,
				SUPPLY_KIND_FIELD: kind,
			}
		).insert()


def ensure_customer(code: str) -> str:
	name, number = CUSTOMERS[code]
	if not frappe.db.exists("Customer", name):
		frappe.get_doc(
			{"doctype": "Customer", "customer_name": name, "customer_type": "Company", "tax_id": number}
		).insert()
	return name


def sale(tag: str, company: str, date: str, code: str, lines: dict, submit: bool = True, **extra) -> str:
	"""Sales Invoice of category Box 1 with one row per kind of supply and amount, unless one with the tag exists."""
	remark = f"MC recap test {tag}"
	existing = frappe.db.get_value("Sales Invoice", {"remarks": remark, "docstatus": ["<", 2]})
	if existing:
		return existing
	sign = -1 if extra.get("is_return") else 1
	doc = frappe.get_doc(
		{
			"doctype": "Sales Invoice",
			"company": company,
			"customer": ensure_customer(code),
			"posting_date": date,
			"set_posting_time": 1,
			"due_date": date,
			"tax_category": BOX_1,
			"remarks": remark,
			"items": [
				{
					"item_code": ITEMS[kind],
					"qty": sign,
					"rate": amount,
					"income_account": account(company, "4300"),
				}
				for kind, amount in lines.items()
			],
			**extra,
		}
	)
	template = f"{BOX_1} - {frappe.get_cached_value('Company', company, 'abbr')}"
	doc.taxes_and_charges = template
	for row in frappe.get_doc("Sales Taxes and Charges Template", template).taxes:
		doc.append("taxes", {field: row.get(field) for field in TAX_FIELDS})
	doc.insert()
	if submit:
		doc.submit()
	return doc.name


def entry(tag: str, company: str, **values) -> str:
	existing = frappe.db.get_value(recap_books.ENTRY_DOCTYPE, {"description": tag, "docstatus": 1})
	if existing:
		return existing
	doc = frappe.get_doc(
		{"doctype": recap_books.ENTRY_DOCTYPE, "company": company, "description": tag, **values}
	)
	doc.insert()
	doc.submit()
	return doc.name


class TestRecapBooks(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		frappe.set_user("Administrator")
		cls.setup = setup_company(
			company_name="MC Test Recap",
			abbr="VSR",
			vat_article=10,
			tax_id="MT11223344",
			fiscal_years=[2025, 2026],
			vat_registered_from="2025-01-01",
		)
		cls.company = cls.setup["company"]
		ensure_items()
		cls.services = sale("de services", cls.company, "2026-07-02", "DE", {SERVICES: 1000})
		# The goods go to Germany: an intra-Community supply (VAT Act, Fifth Schedule, Part One, item 3(1)).
		cls.mixed = sale(
			"de mixed",
			cls.company,
			"2026-08-03",
			"DE",
			{GOODS: 400, SERVICES: 100},
			**{DISPATCHED_FIELD: 1, TRANSPORT_END_FIELD: "Germany"},
		)
		cls.triangular = sale(
			"at triangular", cls.company, "2026-08-10", "AT", {GOODS: 700}, **{TRIANGULAR_FIELD: 1}
		)
		cls.credit = sale(
			"de credit",
			cls.company,
			"2026-09-01",
			"DE",
			{SERVICES: 200},
			is_return=1,
			return_against=cls.services,
		)
		cls.later = sale("de october", cls.company, "2026-10-01", "DE", {SERVICES: 50})
		cls.draft = sale("de draft", cls.company, "2026-09-15", "DE", {SERVICES: 10}, submit=False)
		cls.transfer = entry(
			"recap test transfer",
			cls.company,
			posting_date="2026-09-20",
			entry_type=recap_books.TRANSFER,
			vat_number="it 999 999 999 99",
			party_name="MC Test Recap Own",
			goods_value=1500,
		)
		cls.call_off = entry(
			"recap test call-off",
			cls.company,
			posting_date="2026-09-21",
			entry_type=recap_books.CALL_OFF,
			vat_number="ES99999999Z",
			party_name="MC Test Recap Cliente",
		)

	def report(self, **filters):
		return recapitulative_statement_malta.execute(
			frappe._dict(company=self.company, **FILTERS, **filters)
		)

	def test_setup(self):
		self.assertTrue(frappe.get_meta("Sales Invoice").has_field(TRIANGULAR_FIELD))
		self.assertTrue(frappe.db.exists("Report", "Recapitulative Statement Malta"))
		self.assertEqual(
			frappe.db.get_value(recap_books.ENTRY_DOCTYPE, self.transfer, "vat_number"), "IT99999999999"
		)

	def test_entry_checks(self):
		for number in ("MT12345678", "GR123456789", "123456789"):
			doc = frappe.get_doc(
				{
					"doctype": recap_books.ENTRY_DOCTYPE,
					"company": self.company,
					"posting_date": "2026-09-20",
					"entry_type": recap_books.TRANSFER,
					"vat_number": number,
					"goods_value": 10,
				}
			)
			with self.assertRaises(frappe.ValidationError):
				doc.validate()
		doc = frappe.get_doc(
			{
				"doctype": recap_books.ENTRY_DOCTYPE,
				"company": self.company,
				"posting_date": "2026-09-20",
				"entry_type": recap_books.TRANSFER,
				"vat_number": "IT99999999999",
				"goods_value": 0,
			}
		)
		with self.assertRaises(frappe.ValidationError):
			doc.validate()

	def test_report(self):
		_columns, rows, message = self.report()
		lines = [row for row in rows if row["kind"] == "line"]
		self.assertEqual(
			[(row["vat_number"], row["triangular"], row["goods"], row["services"]) for row in lines],
			[
				("ATU99999999", "YES", 700.0, 0.0),
				("DE999999999", "NO", 400.0, 900.0),
				("IT99999999999", "NO", 1500.0, 0.0),
			],
		)
		self.assertEqual([row["country"] for row in lines], ["AUSTRIA", "GERMANY", "ITALY"])
		total = next(row for row in rows if row["kind"] == "total")
		self.assertEqual((total["goods"], total["services"]), (2600.0, 900.0))
		self.assertEqual([row["voucher_no"] for row in rows if row["kind"] == "call_off"], [self.call_off])
		self.assertEqual(rows[0]["due"].isoformat(), "2026-10-15")
		self.assertIn(self.draft, message)
		self.assertIn("Quarterly statement allowed", message)
		_columns, with_invoices, _message = self.report(show_invoices=1)
		vouchers = [row["voucher_no"] for row in with_invoices if row["kind"] == "supply"]
		for name in (self.services, self.mixed, self.triangular, self.credit, self.transfer):
			self.assertIn(name, vouchers)
		self.assertNotIn(self.later, vouchers)

	def test_upload_files(self):
		recap_books.download(self.company, 2026, "Q3", "pipe")
		self.assertEqual(frappe.response["filename"], "recapitulative-statement-2026-q3.txt")
		self.assertEqual(
			frappe.response["filecontent"].decode("utf-8"),
			"1|ATU99999999|MC TEST RECAP HANDLER|700.00|0.00\r\n"
			"0|DE999999999|MC TEST RECAP KUNDE|400.00|900.00\r\n"
			"0|IT99999999999|MC TEST RECAP OWN|1500.00|0.00\r\n",
		)
		recap_books.download(self.company, 2026, "Q3", "xml")
		text = frappe.response["filecontent"].decode("utf-8")
		self.assertEqual(text.count("<application>"), 3)
		self.assertIn("<customervatno>IT99999999999</customervatno>", text)
		with self.assertRaises(frappe.ValidationError):
			recap_books.download(self.company, 2026, "Q2", "pipe")
