"""Integration tests of the place of supply and the Union scheme on a test site (docs/oss.md): the fields and the
rates set up by the app, the checks of the Malta VAT Registration, the reports "Place of Supply Threshold Malta"
and "OSS Return Malta", the method place_of_supply, and the box of a Union scheme sale in "VAT Return Malta". One
company registered under Article 10 with a registration under the Union scheme; its invoices are booked once per
site, each carrying a tag in its remark. All figures are invented.

Run: bench --site <test site> run-tests --module malta_compliance.tests.test_oss_books
"""

import unittest

import frappe

from malta_compliance.malta_compliance.report.oss_return_malta import oss_return_malta
from malta_compliance.malta_compliance.report.place_of_supply_threshold_malta import (
	place_of_supply_threshold_malta,
)
from malta_compliance.malta_compliance.report.vat_return_malta import vat_return_malta
from malta_compliance.setup import oss as oss_setup
from malta_compliance.setup.company import setup_company
from malta_compliance.setup.vat import DISPATCHED_FIELD, EVIDENCE_FIELD, SUPPLY_KIND_FIELD, account
from malta_compliance.vat import oss_books, registration
from malta_compliance.vat.oss_rules import TBE

ITEM = "MC Test E-Service"
YEARS = list(range(2024, 2028))
MALTA_18 = "VAT Box 18/23 Malta 18%"
UNION = "VAT Box 2 Services Union scheme"
CUSTOMERS = {"DE": ("MC Test Consumer DE", "Germany"), "FR": ("MC Test Consumer FR", "France")}
TAX_FIELDS = ("charge_type", "account_head", "rate", "description", "cost_center")


def ensure_customer(code: str) -> tuple[str, str]:
	name, country = CUSTOMERS[code]
	if not frappe.db.exists("Customer", name):
		frappe.get_doc({"doctype": "Customer", "customer_name": name, "customer_type": "Individual"}).insert()
	address = frappe.db.get_value(
		"Dynamic Link", {"link_doctype": "Customer", "link_name": name, "parenttype": "Address"}, "parent"
	)
	if not address:
		address = (
			frappe.get_doc(
				{
					"doctype": "Address",
					"address_title": name,
					"address_type": "Billing",
					"address_line1": "Street 1",
					"city": "City",
					"country": country,
					"links": [{"link_doctype": "Customer", "link_name": name}],
				}
			)
			.insert()
			.name
		)
	return name, address


def ensure_item() -> None:
	if frappe.db.exists("Item", ITEM):
		return
	frappe.get_doc(
		{
			"doctype": "Item",
			"item_code": ITEM,
			"item_name": "Software subscription",
			"item_group": "Services",
			"stock_uom": "Nos",
			"is_stock_item": 0,
			"is_sales_item": 1,
			SUPPLY_KIND_FIELD: TBE,
		}
	).insert()


def sale(tag: str, company: str, date: str, code: str, category: str, amount: float, rate: float, **extra) -> str:
	"""Submitted Sales Invoice with the rows of the category's template at the rate, unless one with the tag exists."""
	remark = f"MC oss test {tag}"
	existing = frappe.db.get_value("Sales Invoice", {"remarks": remark, "docstatus": 1})
	if existing:
		return existing
	customer, address = ensure_customer(code)
	doc = frappe.get_doc(
		{
			"doctype": "Sales Invoice",
			"company": company,
			"customer": customer,
			"customer_address": address,
			"posting_date": date,
			"set_posting_time": 1,
			"due_date": date,
			"tax_category": category,
			"remarks": remark,
			"items": [
				{
					"item_code": ITEM,
					"qty": -1 if extra.get("is_return") else 1,
					"rate": amount,
					"income_account": account(company, "4300"),
				}
			],
			**extra,
		}
	)
	template = f"{category} - {frappe.get_cached_value('Company', company, 'abbr')}"
	doc.taxes_and_charges = template
	for row in frappe.get_doc("Sales Taxes and Charges Template", template).taxes:
		doc.append("taxes", {**{field: row.get(field) for field in TAX_FIELDS}, "rate": rate})
	doc.insert()
	doc.submit()
	return doc.name


def by_key(rows: list[dict], key: str) -> list[dict]:
	return [row for row in rows if row.get("key") == key]


class TestOSSBooks(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		frappe.set_user("Administrator")
		cls.setup = setup_company(
			company_name="MC Test Union",
			abbr="VSU",
			vat_article=10,
			tax_id="MT87654321",
			fiscal_years=YEARS,
			vat_registered_from="2024-01-01",
		)
		cls.company = cls.setup["company"]
		oss_setup.sync_rates()
		record = registration.get(cls.company)
		if not registration.rows(record, registration.UNION_SCHEME):
			record.append(
				"registrations",
				{"article": registration.UNION_SCHEME, "registration_number": "MT87654321", "from_date": "2025-01-01"},
			)
			record.save()
		ensure_item()
		evidence = [
			{"evidence": "Billing address", "country": "Germany", "provided_by": "Customer"},
			{"evidence": "IP address or geolocation", "country": "Germany", "provided_by": "Customer"},
		]
		cls.de = sale("de 2026", cls.company, "2026-03-01", "DE", MALTA_18, 6000, 18, **{EVIDENCE_FIELD: evidence})
		cls.fr = sale(
			"fr 2026",
			cls.company,
			"2026-07-15",
			"FR",
			UNION,
			4500,
			20,
			**{EVIDENCE_FIELD: [{"evidence": "Billing address", "country": "France", "provided_by": "Customer"}]},
		)
		cls.credit = sale(
			"fr credit 2026", cls.company, "2026-10-10", "FR", UNION, 1000, 20, is_return=1, return_against=cls.fr
		)

	def test_setup(self):
		for doctype, field in (
			("Item", SUPPLY_KIND_FIELD),
			("Sales Invoice Item", SUPPLY_KIND_FIELD),
			("Sales Invoice", DISPATCHED_FIELD),
			("Sales Invoice", EVIDENCE_FIELD),
		):
			self.assertTrue(frappe.get_meta(doctype).has_field(field), f"{doctype}.{field}")
		self.assertTrue(frappe.db.exists("Account", {"company": self.company, "account_number": "2230"}))
		self.assertTrue(frappe.db.exists("Sales Taxes and Charges Template", f"{UNION} - VSU"))
		rates = {(r.state, r.first.year) for r in oss_books.rates()}
		self.assertTrue(any(state == "DE" for state, _year in rates))
		self.assertEqual(
			frappe.db.get_value("Sales Invoice Item", {"parent": self.de}, SUPPLY_KIND_FIELD), TBE
		)

	def test_registration_checks(self):
		record = registration.get(self.company)
		record.append(
			"registrations",
			{"article": registration.UNION_SCHEME, "from_date": "2014-06-01", "to_date": "2014-12-31"},
		)
		with self.assertRaises(frappe.ValidationError):
			record.validate()
		record.reload()
		record.option_notified = "2026-01-01"
		record.option_from = "2026-01-15"
		with self.assertRaises(frappe.ValidationError):
			record.validate()
		record.option_from = "2026-03-01"
		record.option_to = "2026-12-31"
		with self.assertRaises(frappe.ValidationError):
			record.validate()
		record.option_to = "2027-12-31"
		record.validate()

	def test_threshold_report(self):
		_columns, rows, note = place_of_supply_threshold_malta.execute(
			{"company": self.company, "year": 2026, "show_invoices": 1}
		)
		invoices = {row["voucher_no"]: row for row in rows if row.get("voucher_no")}
		self.assertEqual(invoices[self.de]["place"], "Malta")
		self.assertEqual(invoices[self.de]["check"], "ok")
		self.assertEqual(invoices[self.fr]["place"], "FR")
		self.assertIn("evidence", invoices[self.fr]["check"])
		self.assertIn(self.fr, note)
		self.assertIn("Exceeded on", note)

	def test_place_of_supply(self):
		found = oss_books.place_of_supply(self.company, "2026-12-01", TBE, "DE", net=50)
		self.assertEqual(found["where"], "DE")
		self.assertTrue(found["consumer_abroad"])
		self.assertTrue(found["union_scheme"])
		self.assertEqual(found["categories"], [UNION])
		self.assertEqual(found["rates"]["standard"], 19)
		early = oss_books.place_of_supply(self.company, "2026-02-01", TBE, "AT", net=50)
		self.assertEqual(early["where"], "MT")
		self.assertEqual(early["categories"][0], MALTA_18)
		business = oss_books.place_of_supply(self.company, "2026-12-01", TBE, "DE", business=1, net=50)
		self.assertTrue(business["reverse_charge"])
		later = oss_books.place_of_supply(self.company, "2027-02-01", TBE, "AT", net=50)
		self.assertEqual(later["where"], "AT")
		self.assertTrue(later["opted"])

	def test_oss_return(self):
		_columns, rows, note = oss_return_malta.execute({"company": self.company, "year": 2026, "quarter": "Q3"})
		supply = by_key(rows, "supply")
		self.assertEqual(len(supply), 1)
		row = supply[0]
		self.assertEqual((row["state"], row["rate"], row["base"], row["vat"]), ("FR", 20, 4500, 900))
		self.assertEqual(by_key(rows, "total")[0]["vat"], 900)
		self.assertIn("One Stop Shop Q3.2026", note)
		_columns, rows, note = oss_return_malta.execute({"company": self.company, "year": 2026, "quarter": "Q4"})
		corrections = [(r["line"], r["vat"]) for r in by_key(rows, "correction")]
		self.assertEqual(corrections, [("Correction of Q3.2026", -200)])
		self.assertEqual(by_key(rows, "total")[0]["vat"], 0)
		self.assertIn("FR 200.00", note)

	def test_vat_return_box_2(self):
		_columns, rows, note = vat_return_malta.execute(
			{"company": self.company, "year": 2026, "period": "Jul-Sep"}
		)
		box = next(row for row in rows if row.get("key") == "2")
		self.assertEqual(box["base"], 4500)
		self.assertNotIn("Tax rows not counted", note)
