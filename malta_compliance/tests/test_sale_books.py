"""Integration tests of the tax treatment of a sale on a test site (docs/place-of-supply.md): the method treatment,
the category check at the submission of a Sales Invoice, the report "Place of Supply Threshold Malta", the rights of
limited users, and fixed assets and setup Items in the treatment and the declaration of Article 11.

One company under Article 10 with the Union scheme, one under Article 11 from 2025 and one under Articles 11 and 12
with the Union scheme from 2023; invoices with a tag in the remark and limited users are created once per site, the
others rolled back at the end of the test. All figures and names are invented.
Run: bench --site <test site> run-tests --module malta_compliance.tests.test_sale_books
"""

import unittest
from contextlib import contextmanager
from datetime import date
from unittest import mock

import frappe
from frappe.desk import query_report

from malta_compliance.malta_compliance.report.place_of_supply_threshold_malta import (
	place_of_supply_threshold_malta,
)
from malta_compliance.malta_compliance.report.vat_declaration_article_11_malta import (
	vat_declaration_article_11_malta,
)
from malta_compliance.patches.v0_5 import place_of_supply as patch
from malta_compliance.setup import oss as oss_setup
from malta_compliance.setup.capital_allowances import CATEGORIES
from malta_compliance.setup.company import setup_company
from malta_compliance.setup.vat import (
	AS_INVOICED_FIELD,
	CUSTOM_FIELDS,
	DISPATCHED_FIELD,
	EXEMPTION_FIELD,
	EXEMPTION_ITEM_FIELD,
	ITEM_FACTS,
	PLACE_COUNTRY_FIELD,
	PROOF_FIELD,
	SERVICE_RULE_FIELD,
	STORED_FACTS,
	SUPPLY_KIND_FIELD,
	TRANSPORT_END_FIELD,
	VIRTUAL_FIELD,
	account,
)
from malta_compliance.vat import (
	declaration,
	declaration_books,
	oss_books,
	recap_books,
	registration,
	rules,
	sale,
	settlement,
)
from malta_compliance.vat.oss_rules import (
	ACTIVITY,
	GOODS,
	LONG_HIRE,
	PASSENGERS_ACROSS,
	SERVICES,
	TBE,
	WITH_CREDIT,
	WITHOUT_CREDIT,
)

YEARS = [2024, 2025, 2026, 2027]
SERVICE = "MC Test Sale Service"
GOODS_ITEM = "MC Test Sale Goods"
COURSE = "MC Test Sale Course"
BOOK = "MC Test Sale Book"
ZERO = "MC Test Sale Rate 0"
ZERO_EXEMPT = "MC Test Sale Rate 0 Exempt"
STOCK = "MC Test Sale Stock"
PLAIN = "MC Test Sale Plain"
# The fixed-asset Items of capital allowances created by setup_company: the first category, an intangible asset
# and immovable property.
ASSET_ITEM = CATEGORIES[0][0]
IP_ITEM = "CA IP Intellectual Property"
SOFTWARE_ITEM = "CA 02 Computer Software"
LAND_ITEM = "CA Land"
ZERO_TEMPLATE = "Malta VAT 0% - VSS"
CUSTOMERS = {
	"consumer": ("MC Test Sale Consumer DE", None, "Germany"),
	"business": ("MC Test Sale Business DE", "DE999999997", "Germany"),
	"business_us": ("MC Test Sale Business US", "US-99-9999997", "United States"),
	"consumer_it": ("MC Test Sale Consumer IT", None, "Italy"),
}
MALTA_18 = "VAT Box 18/23 Malta 18%"
MALTA_5 = "VAT Box 19/24 Malta 5%"
BOX_1 = "VAT Box 1 EU business customer liable"
BOX_20 = "VAT Box 20 Exempt with credit or export"
BOX_21 = "VAT Box 21 Exempt without credit"
UNION = "VAT Box 2 Services Union scheme"
GOODS_OUTSIDE = "VAT Art 11 Box 1 Goods outside Malta"
SALE_OF_GOODS = "VAT Art 11 Box 1 Sale of goods"
CAPITAL_ASSET = "VAT Art 11 Box 1 Sale of capital asset"
INTANGIBLE_SOLD = "VAT Art 11 Box 2 Sale of capital asset"
SERVICES_11 = "VAT Art 11 Box 2 Services in Malta"
TAX_FIELDS = ("charge_type", "account_head", "rate", "description", "cost_center")
REPORT = "Place of Supply Threshold Malta"
LIMITED_USER = "mc.sale.limited@example.com"
LIMITED_SMALL_USER = "mc.sale.limited.small@example.com"
# The company under Articles 11 and 12 with the Union scheme and a goods option from 2023, and its categories of a sale
# outside Malta.
ASSETS_COMPANY = "MC Test Sale Assets"
GOODS_OUTSIDE_UNION = "VAT Art 11 Box 1 Goods distance sales Union scheme"
SERVICES_OUTSIDE_11 = "VAT Art 11 Box 2 Services outside Malta"
SERVICES_EU_11 = "VAT Art 11 Box 2 Services EU business customer liable"


def ensure_item(code: str, kind: str, company: str, **values) -> None:
	if frappe.db.exists("Item", code):
		return
	doc = frappe.get_doc(
		{
			"doctype": "Item",
			"item_code": code,
			"item_name": code,
			"item_group": "Services",
			"stock_uom": "Nos",
			"is_stock_item": 0,
			"is_sales_item": 1,
			SUPPLY_KIND_FIELD: kind,
			**values,
		}
	)
	doc.insert()


def ensure_customer(key: str) -> str:
	name, number, country = CUSTOMERS[key]
	if not frappe.db.exists("Customer", name):
		frappe.get_doc(
			{
				"doctype": "Customer",
				"customer_name": name,
				"customer_type": "Company" if number else "Individual",
				"tax_id": number,
			}
		).insert()
	if not frappe.db.get_value(
		"Dynamic Link", {"link_doctype": "Customer", "link_name": name, "parenttype": "Address"}
	):
		frappe.get_doc(
			{
				"doctype": "Address",
				"address_title": name,
				"address_type": "Billing",
				"address_line1": "Street 1",
				"city": "City",
				"country": country,
				"is_primary_address": 1,
				"links": [{"link_doctype": "Customer", "link_name": name}],
			}
		).insert()
	return name


def invoice(tag: str, company: str, date: str, customer: str, category: str | None, items: list, **extra):
	"""Sales Invoice with the rows of the category's template, as a draft; an existing one with the tag is returned.
	items: (item code, amount) or (item code, amount, further values of the row)."""
	remark = f"MC sale test {tag}"
	existing = frappe.db.get_value("Sales Invoice", {"remarks": remark, "docstatus": ["<", 2]})
	if existing:
		return frappe.get_doc("Sales Invoice", existing)
	doc = frappe.get_doc(
		{
			"doctype": "Sales Invoice",
			"company": company,
			"customer": customer,
			"posting_date": date,
			"set_posting_time": 1,
			"due_date": date,
			"tax_category": category,
			"remarks": remark,
			"items": [
				{
					"item_code": code,
					"qty": 1,
					"rate": amount,
					"income_account": account(company, "4300"),
					**(row[0] if row else {}),
				}
				for code, amount, *row in items
			],
			**extra,
		}
	)
	template = f"{category} - {frappe.get_cached_value('Company', company, 'abbr')}"
	if category and frappe.db.exists("Sales Taxes and Charges Template", template):
		doc.taxes_and_charges = template
		for row in frappe.get_doc("Sales Taxes and Charges Template", template).taxes:
			doc.append("taxes", {field: row.get(field) for field in TAX_FIELDS})
	doc.insert()
	return doc


def submitted(tag: str, *args, **kwargs) -> str:
	doc = invoice(tag, *args, **kwargs)
	if doc.docstatus == 0:
		doc.submit()
	return doc.name


def ensure_asset(tag: str, company: str, item: str = ASSET_ITEM, first_used: str = "2026-01-15") -> str:
	"""A submitted Asset of the fixed-asset Item first used on first_used, created once per site and tag."""
	name = f"MC Test Sale {tag}"
	existing = frappe.db.get_value("Asset", {"asset_name": name, "docstatus": 1})
	if existing:
		return existing
	doc = frappe.get_doc(
		{
			"doctype": "Asset",
			"asset_name": name,
			"item_code": item,
			"company": company,
			"location": company,
			"purchase_date": first_used,
			"available_for_use_date": first_used,
			"net_purchase_amount": 1000,
			"purchase_amount": 1000,
		}
	)
	doc.insert()
	doc.submit()
	return doc.name


def written(company: str, customer: str, result: dict, lines: list) -> list:
	"""The Sales Invoices written from an answer of treatment with the gross amounts of the lines, as drafts."""
	docs = []
	for number, found in enumerate(result["invoices"]):
		doc = frappe.get_doc(
			{
				"doctype": "Sales Invoice",
				"company": company,
				"customer": customer,
				"posting_date": result["posting_date"],
				"set_posting_time": 1,
				"due_date": result["posting_date"],
				"tax_category": found["tax_category"],
				"taxes_and_charges": found["taxes_and_charges"],
				"taxes": found["taxes"],
				"items": [
					{
						"item_code": row["item_code"],
						"qty": 1,
						"rate": lines[row["index"]]["amount"],
						"item_tax_template": row["item_tax_template"],
						"income_account": row["income_account"],
					}
					for row in result["lines"]
					if row["invoice"] == number
				],
			}
		)
		doc.insert()
		docs.append(doc)
	return docs


@contextmanager
def rolled_back():
	"""Commits are disabled inside the block, and its records are rolled back at the end. The cached documents of the
	changed doctypes are dropped, because a rollback to a savepoint leaves them in Redis."""
	frappe.db.savepoint("mc_sale_books")
	try:
		with mock.patch.object(frappe.local.db, "commit"):
			yield
	finally:
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="mc_sale_books")
		for doctype in ("Address", "Customer", "Item", "Malta VAT Registration"):
			frappe.clear_document_cache(doctype)


def limited_user(company: str, customer: str, user: str = LIMITED_USER) -> str:
	"""A user with the roles Accounts User and Accounts Manager, limited by User Permissions to the company and the
	customer."""
	if not frappe.db.exists("User", user):
		frappe.get_doc(
			{
				"doctype": "User",
				"email": user,
				"first_name": "MC Sale Limited",
				"send_welcome_email": 0,
				"roles": [{"role": "Accounts User"}, {"role": "Accounts Manager"}],
			}
		).insert()
	for allow, value in (("Company", company), ("Customer", customer)):
		if not frappe.db.exists("User Permission", {"user": user, "allow": allow, "for_value": value}):
			frappe.get_doc(
				{
					"doctype": "User Permission",
					"user": user,
					"allow": allow,
					"for_value": value,
					"apply_to_all_doctypes": 1,
				}
			).insert()
	return user


def assets_company() -> str:
	"""ASSETS_COMPANY, registered under Articles 11 and 12, the Union scheme and the goods option from 2023."""
	company = setup_company(
		company_name=ASSETS_COMPANY,
		abbr="VSA",
		vat_article=11,
		tax_id="5566-7799",
		fiscal_years=[2023, *YEARS],
		vat_registered_from="2023-01-01",
		article_12_number="MT55667799",
		article_12_from="2023-01-01",
	)["company"]
	record = registration.get(company)
	if not registration.rows(record, registration.UNION_SCHEME):
		record.append(
			"registrations",
			{
				"article": registration.UNION_SCHEME,
				"registration_number": "MT55667799",
				"from_date": "2023-01-01",
			},
		)
		record.goods_option_notified = "2022-11-01"
		record.goods_option_from = "2023-01-01"
		record.save()
	return company


class TestSaleBooks(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		frappe.set_user("Administrator")
		cls.company = setup_company(
			company_name="MC Test Sale",
			abbr="VSS",
			vat_article=10,
			tax_id="MT55667788",
			fiscal_years=YEARS,
			vat_registered_from="2025-01-01",
		)["company"]
		cls.small = setup_company(
			company_name="MC Test Sale Small",
			abbr="VSM",
			vat_article=11,
			tax_id="5566-7788",
			fiscal_years=YEARS,
			vat_registered_from="2025-01-01",
		)["company"]
		oss_setup.sync_rates()
		record = registration.get(cls.company)
		if not registration.rows(record, registration.UNION_SCHEME):
			record.append(
				"registrations",
				{
					"article": registration.UNION_SCHEME,
					"registration_number": "MT55667788",
					"from_date": "2026-01-01",
				},
			)
			record.save()
		ensure_item(SERVICE, SERVICES, cls.company)
		ensure_item(GOODS_ITEM, GOODS, cls.company)
		ensure_item(COURSE, SERVICES, cls.company, **{SERVICE_RULE_FIELD: ACTIVITY})
		ensure_item(BOOK, GOODS, cls.company, taxes=[{"item_tax_template": "Malta VAT 5% - VSS"}])
		ensure_item(ZERO, SERVICES, cls.company, taxes=[{"item_tax_template": ZERO_TEMPLATE}])
		ensure_item(
			ZERO_EXEMPT,
			SERVICES,
			cls.company,
			taxes=[{"item_tax_template": ZERO_TEMPLATE}],
			**{EXEMPTION_FIELD: WITH_CREDIT, EXEMPTION_ITEM_FIELD: "9"},
		)
		ensure_item(STOCK, "", cls.company, is_stock_item=1)
		ensure_item(PLAIN, "", cls.company)
		cls.consumer = ensure_customer("consumer")
		cls.business = ensure_customer("business")
		cls.as_invoiced = submitted(
			"as invoiced",
			cls.company,
			"2026-03-02",
			cls.consumer,
			BOX_1,
			[(SERVICE, 300)],
			**{AS_INVOICED_FIELD: 1},
		)

	def setUp(self):
		frappe.set_user("Administrator")

	def test_address_of_a_customer_with_several(self):
		"""The country follows the primary address of the Customer, else the address entered by ERPNext on its invoice:
		the preferred billing address among those not disabled, not the first one made."""

		def address(country: str, **values):
			return frappe.get_doc(
				{
					"doctype": "Address",
					"address_title": f"MC Test Sale {country}",
					"address_type": "Billing",
					"address_line1": "Street 1",
					"city": "City",
					"country": country,
					"links": [{"link_doctype": "Customer", "link_name": customer}],
					**values,
				}
			).insert()

		def country() -> str:
			doc = invoice("ad", self.company, "2026-05-10", customer, MALTA_18, [(SERVICE, 100)])
			on_invoice = frappe.db.get_value("Address", doc.customer_address, "country")
			doc.delete()
			return on_invoice

		with rolled_back():
			customer = (
				frappe.get_doc({"doctype": "Customer", "customer_name": "MC Test Sale Addresses"})
				.insert()
				.name
			)
			self.assertEqual(sale.customer_facts(customer).country, "")
			address("Germany", disabled=1)
			address("Italy")
			self.assertEqual((sale.customer_facts(customer).country, country()), ("IT", "Italy"))
			preferred = address("France", is_primary_address=1)
			self.assertEqual((sale.customer_facts(customer).country, country()), ("FR", "France"))
			frappe.db.set_value("Address", preferred.name, "is_primary_address", 0)
			frappe.db.set_value("Customer", customer, "customer_primary_address", preferred.name)
			self.assertEqual(sale.customer_facts(customer).country, "FR")

	def test_fields(self):
		meta = frappe.get_meta
		for doctype in ("Item", "Sales Invoice Item"):
			for field in ITEM_FACTS:
				self.assertTrue(meta(doctype).has_field(field), f"{doctype}.{field}")
		for field in (
			PLACE_COUNTRY_FIELD,
			TRANSPORT_END_FIELD,
			VIRTUAL_FIELD,
			PROOF_FIELD,
			AS_INVOICED_FIELD,
		):
			self.assertTrue(meta("Sales Invoice").has_field(field), field)
		self.assertTrue(meta("Customer").has_field(PROOF_FIELD))
		self.assertTrue(meta(registration.DOCTYPE).has_field("goods_option_from"))
		self.assertTrue(frappe.db.exists("Tax Category", GOODS_OUTSIDE))
		self.assertEqual(frappe.get_meta("Sales Invoice").get_field(PLACE_COUNTRY_FIELD).default, "Malta")

	def test_fields_are_not_printed(self):
		"""No field of the place of supply is printed on the invoice to the customer, and the stored facts of a row are
		shown in the form of a submitted invoice."""
		for doctype in ("Sales Invoice", "Sales Invoice Item"):
			meta = frappe.get_meta(doctype)
			for field in CUSTOM_FIELDS[doctype]:
				found = meta.get_field(field["fieldname"])
				self.assertEqual(
					(field["print_hide"], found.print_hide), (1, 1), f"{doctype}.{field['fieldname']}"
				)
		for field in STORED_FACTS.values():
			found = frappe.get_meta("Sales Invoice Item").get_field(field)
			self.assertEqual((found.hidden, found.read_only), (0, 1), field)
			self.assertEqual(found.depends_on, "eval:doc.docstatus > 0", field)

	def test_patch_creates_the_fields(self):
		patch.execute()
		self.assertTrue(frappe.get_meta(registration.DOCTYPE).has_field("goods_option_from"))
		self.assertTrue(frappe.get_meta("Sales Invoice").has_field(PLACE_COUNTRY_FIELD))
		self.assertTrue(frappe.db.exists("Tax Category", GOODS_OUTSIDE))

	def test_option_notified_before_april_2025_covers_goods(self):
		record = registration.get(self.company)
		lines = [{"item_code": GOODS_ITEM, "amount": 100}]
		facts = {"dispatched": 1, "transport_end": "Germany"}
		try:
			for notified, where in (("2025-04-16", "DE"), ("2025-04-17", "MT")):
				frappe.db.set_value(
					registration.DOCTYPE,
					record.name,
					{
						"option_notified": notified,
						"option_from": "2025-06-01",
						"option_to": None,
						**{field: None for field in registration.GOODS_OPTION},
					},
					update_modified=False,
				)
				result = sale.treatment(self.company, "2026-04-01", self.consumer, lines, facts=facts)
				self.assertEqual(result["lines"][0]["place"]["where"], where, notified)
				self.assertEqual(result["registration"]["goods_option"], where == "DE", notified)
				self.assertTrue(result["registration"]["services_option"], notified)
		finally:
			frappe.db.set_value(
				registration.DOCTYPE,
				record.name,
				{field: None for field in (*registration.SERVICES_OPTION, *registration.GOODS_OPTION)},
				update_modified=False,
			)

	def test_goods_option_checks(self):
		record = registration.get(self.company)
		record.goods_option_notified = "2026-01-01"
		record.goods_option_from = "2026-01-15"
		with self.assertRaises(frappe.ValidationError):
			record.validate()
		record.goods_option_from = "2026-03-01"
		record.goods_option_to = "2026-12-31"
		with self.assertRaises(frappe.ValidationError):
			record.validate()
		record.goods_option_to = "2027-12-31"
		record.validate()

	def test_method_in_malta_and_rates(self):
		result = sale.treatment(
			self.company,
			"2026-04-01",
			self.consumer,
			[{"item_code": SERVICE, "amount": 100}, {"item_code": BOOK, "amount": 50}],
		)
		first, second = result["lines"]
		self.assertEqual(first["place"]["where"], "MT")
		self.assertIn("Part Two, item 2(b)", first["place"]["source"])
		self.assertEqual((first["tax_category"], second["tax_category"]), (MALTA_18, MALTA_5))
		self.assertEqual(second["item_tax_template"], "Malta VAT 5% - VSS")
		self.assertEqual(first["income_account"], account(self.company, "4300"))
		self.assertEqual(len(result["invoices"]), 1)
		self.assertEqual(result["invoices"][0]["taxes_and_charges"], f"{MALTA_18} - VSS")
		self.assertEqual(result["invoices"][0]["taxes"][0]["rate"], 18)
		self.assertEqual(result["registration"]["article"], registration.ARTICLE_10)
		gross = sale.treatment(
			self.company,
			"2026-04-01",
			self.consumer,
			[{"item_code": SERVICE, "amount": 118}],
			amounts_include_vat=1,
		)
		self.assertEqual(gross["lines"][0]["net"], 100)
		self.assertEqual(gross["invoices"][0]["taxes"][0]["included_in_print_rate"], 1)

	def test_method_business_export_and_grouping(self):
		result = sale.treatment(
			self.company,
			"2026-04-01",
			self.business,
			[{"item_code": SERVICE, "amount": 100}, {"item_code": GOODS_ITEM, "amount": 400}],
			facts={"dispatched": 1},
		)
		self.assertEqual([row["tax_category"] for row in result["lines"]], [BOX_1, BOX_1])
		self.assertTrue(result["lines"][1]["place"]["intra_community"])
		self.assertEqual(result["lines"][0]["income_account"], account(self.company, "4100"))
		self.assertEqual(len(result["invoices"]), 1)
		export = sale.treatment(
			self.company,
			"2026-04-01",
			{"country": "United States"},
			[{"item_code": GOODS_ITEM, "amount": 400}],
			facts={"dispatched": 1},
		)
		self.assertEqual(export["lines"][0]["tax_category"], BOX_20)
		self.assertIn("Part One, item 1(1)", export["lines"][0]["place"]["exemption_source"])

	def test_method_union_scheme_missing_and_not_covered(self):
		streamed = sale.treatment(
			self.company,
			"2026-04-01",
			{"country": "DE"},
			[{"item_code": COURSE, "amount": 119}],
			facts={VIRTUAL_FIELD.removeprefix("mc_"): 1},
			amounts_include_vat=1,
		)
		line = streamed["lines"][0]
		self.assertEqual((line["place"]["where"], line["tax_category"]), ("DE", UNION))
		self.assertEqual(line["net"], 100)
		self.assertEqual(line["income_account"], account(self.company, "4200"))
		self.assertEqual(streamed["invoices"][0]["taxes"][0]["rate"], 19)
		missing = sale.treatment(
			self.company,
			"2026-04-01",
			{"business": 0},
			[{"item_code": GOODS_ITEM, "amount": 10}],
			facts={"dispatched": 1},
		)
		self.assertEqual(missing["missing"][0]["field"], "transport_end")
		self.assertEqual(missing["invoices"], [])
		across = sale.treatment(
			self.company,
			"2026-04-01",
			self.consumer,
			[{"item_code": SERVICE, "amount": 10, "service_rule": PASSENGERS_ACROSS}],
		)
		self.assertEqual(len(across["not_covered"]), 1)

	def test_check_stops_and_lets_pass(self):
		draft = invoice("wrong category", self.company, "2026-05-02", self.consumer, BOX_1, [(SERVICE, 100)])
		with self.assertRaises(frappe.ValidationError) as raised:
			draft.submit()
		self.assertIn("Rows 1", str(raised.exception))
		self.assertIn(f"expected tax category {MALTA_18}", str(raised.exception))
		self.assertIn("in the section Place of Supply and on the item rows", str(raised.exception))
		draft.reload()
		self.assertEqual(draft.docstatus, 0)
		self.assertEqual(frappe.db.get_value("Sales Invoice", self.as_invoiced, "docstatus"), 1)
		before = invoice(
			"before registration", self.company, "2024-12-30", self.consumer, BOX_1, [(SERVICE, 100)]
		)
		sale.check_submission(before)
		without = invoice(
			"without category", self.company, "2026-05-03", self.consumer, None, [(SERVICE, 100)]
		)
		with self.assertRaises(frappe.ValidationError) as raised:
			sale.check_submission(without)
		self.assertIn("The invoice has no tax category", str(raised.exception))
		self.assertIn(f"expected tax category {MALTA_18}", str(raised.exception))
		for left_out in ({"is_opening": "Yes"}, {"is_consolidated": 1}):
			doc = frappe.get_doc(
				{
					"doctype": "Sales Invoice",
					"company": self.company,
					"customer": self.consumer,
					"posting_date": "2026-05-03",
					"items": [{"item_code": SERVICE, "qty": 1, "rate": 100}],
					**left_out,
				}
			)
			sale.check_submission(doc)
		goods = invoice(
			"goods dispatched",
			self.company,
			"2026-05-04",
			self.business,
			BOX_1,
			[(GOODS_ITEM, 100)],
			**{DISPATCHED_FIELD: 1},
		)
		sale.check_submission(goods)

	def test_report_lists_every_kind(self):
		_columns, rows, note = place_of_supply_threshold_malta.execute(
			{"company": self.company, "year": 2026, "show_invoices": 1}
		)
		lines = {row["voucher_no"]: row for row in rows if row.get("voucher_no")}
		self.assertIn("tax as invoiced", lines[self.as_invoiced]["check"])
		self.assertEqual(lines[self.as_invoiced]["expected"], MALTA_18)
		self.assertTrue(lines[self.as_invoiced]["line"].startswith("Service"))
		self.assertIn("Tax as Invoiced (1)", note)

	def test_company_without_registration(self):
		before = submitted(
			"before registration submitted",
			self.company,
			"2024-12-27",
			self.consumer,
			BOX_1,
			[(SERVICE, 100)],
		)
		_columns, rows, _note = place_of_supply_threshold_malta.execute(
			{"company": self.company, "year": 2024, "show_invoices": 1}
		)
		listed = {row["voucher_no"]: row for row in rows if row.get("voucher_no")}
		self.assertEqual(
			listed[before]["check"], "category not checked: no registration under Article 10 or Article 11"
		)
		result = sale.treatment(
			self.company, "2024-06-03", self.consumer, [{"item_code": SERVICE, "amount": 100}]
		)
		self.assertIsNone(result["registration"]["article"])
		self.assertIn(
			"no registration under Article 10 or Article 11 on 2024-06-03", result["registration"]["note"]
		)
		self.assertIn("the answer follows Article 10", result["registration"]["note"])
		self.assertEqual(result["lines"][0]["tax_category"], MALTA_18)
		registered = sale.treatment(
			self.company, "2026-04-01", self.consumer, [{"item_code": SERVICE, "amount": 100}]
		)
		self.assertIsNone(registered["registration"]["note"])

	def test_amounts_with_vat_under_article_11_and_the_union_scheme(self):
		in_malta = sale.treatment(
			self.small,
			"2026-04-01",
			self.consumer,
			[{"item_code": SERVICE, "amount": 118}],
			amounts_include_vat=1,
		)
		line = in_malta["lines"][0]
		self.assertEqual((line["place"]["where"], line["net"]), ("MT", 118))
		self.assertFalse(
			any(row["included_in_print_rate"] for found in in_malta["invoices"] for row in found["taxes"])
		)
		outside = sale.treatment(
			self.small,
			"2026-04-01",
			self.consumer,
			[{"item_code": GOODS_ITEM, "amount": 400}],
			facts={"place_country": "Italy", "installed": 1},
			amounts_include_vat=1,
		)
		self.assertEqual((outside["lines"][0]["place"]["where"], outside["lines"][0]["net"]), ("IT", 400))
		union = sale.treatment(
			self.company,
			"2026-04-01",
			{"country": "DE"},
			[{"item_code": COURSE, "amount": 119}],
			facts={VIRTUAL_FIELD.removeprefix("mc_"): 1},
			amounts_include_vat=1,
		)
		self.assertEqual((union["lines"][0]["tax_category"], union["lines"][0]["net"]), (UNION, 100))

	def test_rights_of_a_user_limited_to_one_company(self):
		user = limited_user(self.company, self.consumer)
		lines = [{"item_code": SERVICE, "amount": 100}]
		frappe.set_user(user)
		try:
			own = sale.treatment(self.company, "2026-04-01", self.consumer, lines)
			self.assertEqual(own["lines"][0]["tax_category"], MALTA_18)
			refused = {
				"treatment, other company": lambda: sale.treatment(
					self.small, "2026-04-01", self.consumer, lines
				),
				"treatment, other customer": lambda: sale.treatment(
					self.company, "2026-04-01", self.business, lines
				),
				"place_of_supply": lambda: oss_books.place_of_supply(
					self.small, "2026-04-01", SERVICES, "DE"
				),
				"report execute": lambda: place_of_supply_threshold_malta.execute(
					{"company": self.small, "year": 2026}
				),
				"report run": lambda: query_report.run(REPORT, filters={"company": self.small, "year": 2026}),
				"create_settlement": lambda: settlement.create_settlement(
					{"company": self.small, "year": 2026, "period": "Q1"}, 0
				),
			}
			for label, call in refused.items():
				with self.subTest(label), self.assertRaises(frappe.PermissionError):
					call()
		finally:
			frappe.set_user("Administrator")

	def test_wrong_input_is_refused(self):
		line = {"item_code": SERVICE, "amount": 100}

		def treat(lines=None, company=None, customer=None):
			return sale.treatment(
				company or self.company, "2026-04-01", customer or self.consumer, lines or [line]
			)

		refused = {
			"unknown customer": lambda: treat(customer="MC Test Sale Unknown"),
			"unknown item": lambda: treat([{**line, "item_code": "MC Test Sale Unknown"}]),
			"kind": lambda: treat([{**line, "kind": "Unknown"}]),
			"service_rule": lambda: treat([{**line, "service_rule": "Unknown"}]),
			"special_goods": lambda: treat(
				[{"item_code": GOODS_ITEM, "amount": 100, "special_goods": "Unknown"}]
			),
			"exemption": lambda: treat([{**line, "exemption": "Unknown"}]),
			"rate 99": lambda: treat([{**line, "rate": 99}]),
			"rate not a number": lambda: treat([{**line, "rate": "high"}]),
			"amount missing": lambda: treat([{"item_code": SERVICE}]),
			"amount not a number": lambda: treat([{**line, "amount": "high"}]),
			"amount negative": lambda: treat([{**line, "amount": -1}]),
		}
		for label, call in refused.items():
			with self.subTest(label), self.assertRaises(frappe.ValidationError):
				call()
		with self.assertRaises(frappe.PermissionError):
			treat(company="MC Test Sale Unknown")
		zero = treat([{**line, "amount": 0}])
		self.assertEqual((zero["lines"][0]["net"], zero["lines"][0]["tax_category"]), (0, MALTA_18))
		self.assertEqual(treat([{**line, "rate": "12"}])["lines"][0]["rate"], 12)

	def test_source_above_the_threshold(self):
		result = sale.treatment(
			self.company, "2026-04-01", self.consumer, [{"item_code": SERVICE, "kind": TBE, "amount": 20000}]
		)
		found = result["lines"][0]["place"]
		self.assertEqual(found["where"], "DE")
		self.assertTrue(found["source"].endswith("item 10(1) to (4) (L.N. 220 of 2020)"), found["source"])

	def test_net_amounts_equal_those_of_a_sales_invoice(self):
		at_12 = {"item_code": SERVICE, "amount": 0.14, "rate": 12}
		cases = (
			[at_12],
			[at_12, {"item_code": BOOK, "amount": 0.14}, at_12],
			[{"item_code": SERVICE, "amount": 0.15}] * 2,
		)
		for lines in cases:
			result = sale.treatment(self.company, "2026-04-01", self.consumer, lines, amounts_include_vat=1)
			docs = written(self.company, self.consumer, result, lines)
			try:
				self.assertEqual(
					[item.base_net_amount for doc in docs for item in doc.items],
					[row["net"] for row in result["lines"]],
				)
			finally:
				for doc in docs:
					frappe.delete_doc("Sales Invoice", doc.name)
		self.assertEqual([row["net"] for row in result["lines"]], [0.13, 0.12])

	def test_near_the_threshold(self):
		line = {"item_code": SERVICE, "kind": TBE}
		probe = sale.treatment(self.company, "2026-04-01", self.consumer, [{**line, "amount": 0}])
		room = probe["threshold"]["amount"] - probe["threshold"]["total"]
		self.assertGreater(room, 1000)
		for factor, where in ((1.10, "MT"), (1.30, "DE")):
			gross = [{**line, "amount": round(room * factor, 2)}]
			first = sale.treatment(self.company, "2026-04-01", self.consumer, gross, amounts_include_vat=1)
			self.assertEqual(
				first, sale.treatment(self.company, "2026-04-01", self.consumer, gross, amounts_include_vat=1)
			)
			self.assertEqual(first["lines"][0]["place"]["where"], where)
			net = [{**line, "amount": first["lines"][0]["net"]}]
			self.assertEqual(
				sale.treatment(self.company, "2026-04-01", self.consumer, net)["lines"][0]["place"]["where"],
				where,
			)
		between = sale.treatment(
			self.company,
			"2026-04-01",
			self.consumer,
			[{**line, "amount": round(room * 1.185, 2)}],
			amounts_include_vat=1,
		)
		self.assertEqual(between["missing"][0]["field"], sale.NET_AMOUNT)
		self.assertIsNone(between["lines"][0]["place"])
		self.assertEqual(between["invoices"], [])

	def test_article_11_goods_outside_malta(self):
		result = sale.treatment(
			self.small,
			"2026-04-01",
			self.consumer,
			[{"item_code": GOODS_ITEM, "amount": 400}],
			facts={"place_country": "Italy", "installed": 1},
		)
		line = result["lines"][0]
		self.assertEqual((line["place"]["where"], line["tax_category"]), ("IT", GOODS_OUTSIDE))
		self.assertEqual(line["income_account"], account(self.small, "4200"))
		self.assertIsNone(result["invoices"][0]["taxes_and_charges"])
		self.assertEqual(result["registration"]["article"], registration.ARTICLE_11)
		in_malta = sale.treatment(
			self.small, "2026-04-01", self.consumer, [{"item_code": SERVICE, "amount": 10}]
		)
		self.assertEqual(in_malta["lines"][0]["tax_category"], "VAT Art 11 Box 2 Services in Malta")

	def test_rate_0_needs_an_exemption(self):
		with self.assertRaises(frappe.ValidationError) as raised:
			sale.treatment(
				self.company, "2026-04-01", self.consumer, [{"item_code": SERVICE, "amount": 100, "rate": 0}]
			)
		self.assertIn(
			"rate 0 is none of the rates of a supply taxable in Malta, 18, 12, 7, 5", str(raised.exception)
		)
		self.assertIn("names its exemption in exemption and exemption_item", str(raised.exception))
		result = sale.treatment(
			self.company,
			"2026-04-01",
			self.consumer,
			[{"item_code": SERVICE, "amount": 100}, {"item_code": ZERO, "amount": 50}],
		)
		first, second = result["lines"]
		self.assertEqual(second["place"]["where"], "MT")
		self.assertEqual(
			[second[key] for key in ("tax_category", "categories", "rate", "item_tax_template", "invoice")],
			[None, [], None, None, None],
		)
		self.assertIsNone(second["income_account"])
		self.assertEqual(
			[(row["line"], row["field"], row["provision"]) for row in result["missing"]],
			[(1, "exemption", "VAT Act, art. 9(1)(a) and 19; Fifth Schedule")],
		)
		self.assertIn("The rate 0 of the Item", result["missing"][0]["message"])
		self.assertEqual((first["tax_category"], first["invoice"]), (MALTA_18, 0))
		self.assertEqual([found["lines"] for found in result["invoices"]], [[0]])
		for exemption, category in ((WITH_CREDIT, BOX_20), (WITHOUT_CREDIT, BOX_21)):
			exempt = sale.treatment(
				self.company,
				"2026-04-01",
				self.consumer,
				[{"item_code": ZERO, "amount": 50, "exemption": exemption, "exemption_item": "9"}],
			)
			self.assertEqual(exempt["lines"][0]["tax_category"], category, exemption)
			self.assertEqual((exempt["missing"], len(exempt["invoices"])), ([], 1), exemption)
		small = sale.treatment(self.small, "2026-04-01", self.consumer, [{"item_code": ZERO, "amount": 50}])
		self.assertEqual((small["lines"][0]["tax_category"], small["missing"]), (SERVICES_11, []))

	def test_check_stops_a_row_at_rate_0_without_an_exemption(self):
		def with_template(doc):
			if doc.items[-1].item_tax_template != ZERO_TEMPLATE:
				doc.items[-1].item_tax_template = ZERO_TEMPLATE
				doc.save()
			self.assertEqual(doc.items[-1].item_tax_template, ZERO_TEMPLATE)
			return doc

		draft = with_template(
			invoice(
				"rate 0", self.company, "2026-05-05", self.consumer, MALTA_18, [(SERVICE, 100), (ZERO, 50)]
			)
		)
		with self.assertRaises(frappe.ValidationError) as raised:
			draft.submit()
		message = str(raised.exception)
		self.assertIn(f"Row 2: the Item Tax Template {ZERO_TEMPLATE} without an exemption", message)
		self.assertIn("Malta VAT Exemption and Malta VAT Exemption Item", message)
		self.assertNotIn("does not fit the place of supply", message)
		draft.reload()
		self.assertEqual(draft.docstatus, 0)
		draft.set(AS_INVOICED_FIELD, 1)
		sale.check_submission(draft)
		draft.set(AS_INVOICED_FIELD, 0)
		draft.items[-1].set(EXEMPTION_FIELD, WITH_CREDIT)
		self.assertEqual(sale.unrated_rows(draft), [])
		on_item = frappe.get_doc(
			{
				"doctype": "Sales Invoice",
				"company": self.company,
				"items": [{"item_code": ZERO_EXEMPT, "item_tax_template": ZERO_TEMPLATE}],
			}
		)
		self.assertEqual(sale.unrated_rows(on_item), [])
		abroad = with_template(
			invoice("rate 0 business", self.company, "2026-05-05", self.business, BOX_1, [(ZERO, 50)])
		)
		sale.check_submission(abroad)

	def test_default_kind_of_an_item(self):
		self.assertFalse(frappe.db.get_value("Item", ASSET_ITEM, SUPPLY_KIND_FIELD))
		facts = oss_books.item_facts([STOCK, ASSET_ITEM, PLAIN])
		self.assertEqual(
			{code: (found["kind"], found["fixed_asset"]) for code, found in facts.items()},
			{STOCK: (GOODS, False), ASSET_ITEM: (GOODS, True), PLAIN: (SERVICES, False)},
		)

	def test_fixed_asset_under_article_11(self):
		result = sale.treatment(
			self.small,
			"2026-04-01",
			self.consumer,
			[{"item_code": ASSET_ITEM, "amount": 500}, {"item_code": GOODS_ITEM, "amount": 400}],
		)
		asset, goods = result["lines"]
		self.assertEqual((asset["kind"], asset["place"]["where"]), (GOODS, "MT"))
		self.assertEqual((asset["tax_category"], goods["tax_category"]), (CAPITAL_ASSET, SALE_OF_GOODS))
		self.assertEqual(asset["categories"], [SALE_OF_GOODS, CAPITAL_ASSET])
		held = {"asset": ensure_asset("asset held", self.small)}
		wrong = invoice(
			"asset as services",
			self.small,
			"2026-05-06",
			self.consumer,
			SERVICES_11,
			[(ASSET_ITEM, 500, held)],
		)
		with self.assertRaises(frappe.ValidationError) as raised:
			sale.check_submission(wrong)
		self.assertIn(
			f"expected tax category {CAPITAL_ASSET}, also fitting {SALE_OF_GOODS}", str(raised.exception)
		)
		goods = invoice(
			"goods and asset as services",
			self.small,
			"2026-05-06",
			self.consumer,
			SERVICES_11,
			[(GOODS_ITEM, 400), (ASSET_ITEM, 500, held)],
		)
		with self.assertRaises(frappe.ValidationError) as raised:
			sale.check_submission(goods)
		self.assertIn("Rows 1, 2 (Goods): place of supply Malta", str(raised.exception))
		self.assertIn(
			f"expected tax category {SALE_OF_GOODS}, also fitting {CAPITAL_ASSET}", str(raised.exception)
		)
		for category in (SALE_OF_GOODS, CAPITAL_ASSET):
			sale.check_submission(
				invoice(
					f"asset {category}",
					self.small,
					"2026-05-06",
					self.consumer,
					category,
					[(ASSET_ITEM, 500, held)],
				)
			)
		as_invoiced = submitted(
			"asset as invoiced",
			self.small,
			"2026-05-07",
			self.consumer,
			SERVICES_11,
			[(ASSET_ITEM, 500, {"asset": ensure_asset("asset sold as invoiced", self.small)})],
			**{AS_INVOICED_FIELD: 1},
		)
		_columns, rows, _note = place_of_supply_threshold_malta.execute(
			{"company": self.small, "year": 2026, "show_invoices": 1}
		)
		listed = {row["voucher_no"]: row for row in rows if row.get("voucher_no")}
		self.assertEqual(listed[as_invoiced]["expected"], CAPITAL_ASSET)

	def test_fixed_asset_dispatched_to_a_consumer(self):
		result = sale.treatment(
			self.company,
			"2026-04-01",
			self.consumer,
			[{"item_code": ASSET_ITEM, "amount": 500}],
			facts={"dispatched": 1, "transport_end": "Germany"},
		)
		line = result["lines"][0]
		self.assertEqual(line["kind"], GOODS)
		self.assertIn("Part One, item 4", line["place"]["source"])

	def test_fixed_asset_in_the_recapitulative_statement(self):
		name = submitted(
			"asset to a business",
			self.company,
			"2026-11-03",
			self.business,
			BOX_1,
			[(ASSET_ITEM, 500, {"asset": ensure_asset("asset to a business", self.company)})],
			**{DISPATCHED_FIELD: 1, TRANSPORT_END_FIELD: "Germany"},
		)
		supplies = recap_books.invoice_supplies(self.company, date(2026, 10, 1), date(2026, 12, 31))
		found = {supply.name: (supply.goods, supply.services) for supply in supplies}
		self.assertEqual(found[name], (50000, 0))

	def test_rate_0_check_under_article_11(self):
		"""The rows at rate 0 are checked under Article 10 only: under Article 11 a Malta rate category is stopped by the
		place of supply, without a row message. Such a row is set in memory, as an Article 11 company has no Item Tax
		Templates."""
		draft = invoice(
			"rate 0 under article 11", self.small, "2026-05-05", self.consumer, MALTA_18, [(ZERO, 50)]
		)
		draft.items[0].item_tax_template = "Malta VAT 0% - VSM"
		with self.assertRaises(frappe.ValidationError) as raised:
			sale.check_submission(draft)
		message = str(raised.exception)
		self.assertIn(f"The tax category {MALTA_18} does not fit the place of supply", message)
		self.assertIn(f"expected tax category {SERVICES_11}", message)
		self.assertNotIn("without an exemption", message)

	def test_setup_items_of_intangible_and_immovable_assets(self):
		facts = oss_books.item_facts([IP_ITEM, SOFTWARE_ITEM, LAND_ITEM])
		self.assertEqual(
			{
				code: (found["kind"], found[EXEMPTION_FIELD], found[EXEMPTION_ITEM_FIELD])
				for code, found in facts.items()
			},
			{
				IP_ITEM: (SERVICES, "", ""),
				SOFTWARE_ITEM: (SERVICES, "", ""),
				LAND_ITEM: (GOODS, WITHOUT_CREDIT, "item 1(2)"),
			},
		)
		result = sale.treatment(
			self.company,
			"2026-04-01",
			self.consumer,
			[{"item_code": IP_ITEM, "amount": 100}, {"item_code": LAND_ITEM, "amount": 1000}],
		)
		ip, land = result["lines"]
		self.assertEqual((ip["kind"], ip["place"]["where"], ip["tax_category"]), (SERVICES, "MT", MALTA_18))
		self.assertIn("Third Schedule, Part Two, item 2(b)", ip["place"]["source"])
		self.assertEqual((land["kind"], land["place"]["where"], land["tax_category"]), (GOODS, "MT", BOX_21))
		self.assertEqual(
			(land["exemption"], land["exemption_item"], land["place"]["exemption_source"]),
			(WITHOUT_CREDIT, "item 1(2)", "VAT Act, Fifth Schedule, Part Two, item 1(2)"),
		)
		self.assertEqual((land["rate"], land["item_tax_template"], result["missing"]), (None, None, []))
		small = sale.treatment(
			self.small,
			"2026-04-01",
			self.consumer,
			[{"item_code": IP_ITEM, "amount": 100}, {"item_code": LAND_ITEM, "amount": 1000}],
		)
		ip, land = small["lines"]
		self.assertEqual(
			(ip["tax_category"], ip["categories"]), (INTANGIBLE_SOLD, [SERVICES_11, INTANGIBLE_SOLD])
		)
		self.assertEqual(ip["income_account"], account(self.small, "4300"))
		self.assertEqual(land["tax_category"], CAPITAL_ASSET)

	def test_intangible_asset_under_article_11(self):
		held = {"asset": ensure_asset("intangible held", self.small, IP_ITEM)}
		wrong = invoice(
			"intangible as goods",
			self.small,
			"2026-05-06",
			self.consumer,
			SALE_OF_GOODS,
			[(IP_ITEM, 500, held)],
		)
		with self.assertRaises(frappe.ValidationError) as raised:
			sale.check_submission(wrong)
		self.assertIn("Rows 1 (Services): place of supply Malta", str(raised.exception))
		self.assertIn(
			f"expected tax category {INTANGIBLE_SOLD}, also fitting {SERVICES_11}", str(raised.exception)
		)
		mixed = invoice(
			"service and intangible as goods",
			self.small,
			"2026-05-06",
			self.consumer,
			SALE_OF_GOODS,
			[(SERVICE, 400), (IP_ITEM, 500, held)],
		)
		with self.assertRaises(frappe.ValidationError) as raised:
			sale.check_submission(mixed)
		self.assertIn("Rows 1, 2 (Services): place of supply Malta", str(raised.exception))
		self.assertIn(
			f"expected tax category {SERVICES_11}, also fitting {INTANGIBLE_SOLD}", str(raised.exception)
		)
		for category in (SERVICES_11, INTANGIBLE_SOLD):
			sale.check_submission(
				invoice(
					f"intangible {category}",
					self.small,
					"2026-05-06",
					self.consumer,
					category,
					[(IP_ITEM, 500, held)],
				)
			)
		as_invoiced = submitted(
			"intangible as invoiced",
			self.small,
			"2026-05-07",
			self.consumer,
			SALE_OF_GOODS,
			[(IP_ITEM, 500, {"asset": ensure_asset("intangible sold as invoiced", self.small, IP_ITEM)})],
			**{AS_INVOICED_FIELD: 1},
		)
		_columns, rows, _note = place_of_supply_threshold_malta.execute(
			{"company": self.small, "year": 2026, "show_invoices": 1}
		)
		listed = {row["voucher_no"]: row for row in rows if row.get("voucher_no")}
		self.assertEqual(listed[as_invoiced]["expected"], INTANGIBLE_SOLD)

	def test_intangible_asset_in_the_declaration_of_article_11(self):
		name = submitted(
			"intangible sold",
			self.small,
			"2026-05-08",
			self.consumer,
			INTANGIBLE_SOLD,
			[(IP_ITEM, 4000, {"asset": ensure_asset("intangible sold", self.small, IP_ITEM)})],
		)
		_columns, rows, _note = vat_declaration_article_11_malta.execute(
			{"company": self.small, "year": 2026, "show_invoices": 1}
		)
		keys = [row.get("key") for row in rows]
		in_box_2 = rows[keys.index("box_2") + 1 : keys.index("box_3")]
		self.assertIn((name, 4000.0), [(row["voucher_no"], row["amount"]) for row in in_box_2])
		documents = declaration_books.documents(self.small, date(2026, 1, 1), date(2026, 12, 31))
		sold = next(document for document in documents if document.name == name)
		self.assertEqual((sold.category, sold.amount), (INTANGIBLE_SOLD, 400000))
		version = rules.small_enterprise(date(2026, 12, 31))
		self.assertEqual(declaration.turnover_amount(sold, version), 0)
		counted = declaration.turnover(documents, date(2026, 1, 1), date(2026, 12, 31), version)
		self.assertEqual(rows[keys.index("turnover_2026-12-31")]["amount"], counted / 100)

	def test_union_scheme_lines_in_two_member_states(self):
		lines = [
			{"item_code": COURSE, "amount": 122},
			{"item_code": SERVICE, "amount": 119, "service_rule": LONG_HIRE},
		]
		for gross, nets, taxes in ((1, [100, 100], [22, 19]), (0, [122, 119], [26.84, 22.61])):
			result = sale.treatment(
				self.company,
				"2026-06-01",
				self.consumer,
				lines,
				facts={"place_country": "IT"},
				amounts_include_vat=gross,
			)
			self.assertEqual(
				[(row["place"]["where"], row["tax_category"], row["net"]) for row in result["lines"]],
				[("IT", UNION, nets[0]), ("DE", UNION, nets[1])],
			)
			self.assertEqual([found["lines"] for found in result["invoices"]], [[0], [1]])
			self.assertEqual([found["taxes"][0]["rate"] for found in result["invoices"]], [22, 19])
			self.assertEqual([found["rates"]["standard"] for found in result["invoices"]], [22, 19])
			docs = []
			try:
				for number, found in enumerate(result["invoices"]):
					row = result["lines"][number]
					doc = frappe.get_doc(
						{
							"doctype": "Sales Invoice",
							"company": self.company,
							"customer": self.consumer,
							"posting_date": "2026-06-01",
							"set_posting_time": 1,
							"due_date": "2026-06-01",
							"tax_category": found["tax_category"],
							"taxes_and_charges": found["taxes_and_charges"],
							"taxes": found["taxes"],
							PLACE_COUNTRY_FIELD: "Italy",
							"items": [
								{
									"item_code": row["item_code"],
									"qty": 1,
									"rate": lines[number]["amount"],
									"income_account": row["income_account"],
									SERVICE_RULE_FIELD: lines[number].get("service_rule"),
								}
							],
						}
					)
					doc.insert()
					docs.append(doc)
					sale.check_submission(doc)
				self.assertEqual([doc.taxes[0].tax_amount for doc in docs], taxes)
				self.assertEqual([doc.items[0].base_net_amount for doc in docs], nets)
			finally:
				for doc in docs:
					frappe.delete_doc("Sales Invoice", doc.name)

	def test_unknown_countries_are_refused(self):
		goods = [{"item_code": GOODS_ITEM, "amount": 100}]

		def treat(customer=None, **facts):
			return sale.treatment(self.company, "2026-04-01", customer or self.consumer, goods, facts=facts)

		calls = {
			"customer country": lambda value: treat({"country": value}),
			"place_country": lambda value: treat(place_country=value),
			"transport_end": lambda value: treat(dispatched=1, transport_end=value),
		}
		for argument, call in calls.items():
			for value in ("QZ", "Atlantis"):
				with self.subTest(argument=argument, value=value):
					with self.assertRaises(frappe.ValidationError) as raised:
						call(value)
					self.assertIn(f"{argument} {value} names no Country", str(raised.exception))
		self.assertEqual(treat({"country": "it"})["customer"]["country"], "IT")
		self.assertEqual(treat({"country": "italy"})["customer"]["country"], "IT")
		self.assertEqual(treat(place_country="it")["lines"][0]["place"]["where"], "IT")
		ended = treat(dispatched=1, transport_end="it")
		self.assertEqual((ended["missing"], ended["lines"][0]["place"]["where"]), ([], "MT"))
		self.assertIn("item 4", ended["lines"][0]["place"]["source"])

	def test_report_and_method_by_read_permission(self):
		other = submitted(
			"rights other customer", self.company, "2026-06-10", self.business, BOX_1, [(SERVICE, 100)]
		)
		own = submitted(
			"rights own customer", self.company, "2026-06-10", self.consumer, MALTA_18, [(SERVICE, 100)]
		)
		filters = {"company": self.company, "year": 2026, "show_invoices": 1}
		_columns, every_row, _note = place_of_supply_threshold_malta.execute(filters)
		frappe.set_user(limited_user(self.company, self.consumer))
		try:
			_columns, rows, note = place_of_supply_threshold_malta.execute(filters)
			refused = {
				"invoice": lambda: oss_books.place_of_supply(
					self.company, "2026-06-10", SERVICES, "DE", invoice=other
				),
				"against": lambda: oss_books.place_of_supply(
					self.company, "2026-06-12", SERVICES, "DE", against=other
				),
			}
			for label, call in refused.items():
				with self.subTest(label), self.assertRaises(frappe.PermissionError):
					call()
			readable = oss_books.place_of_supply(self.company, "2026-06-10", SERVICES, "DE", invoice=own)
		finally:
			frappe.set_user("Administrator")
		listed = [row["voucher_no"] for row in rows if row.get("voucher_no")]
		every = [row["voucher_no"] for row in every_row if row.get("voucher_no")]
		hidden = [name for name in every if name not in listed]
		self.assertIn(own, listed)
		self.assertIn(other, hidden)
		self.assertEqual(
			{frappe.db.get_value("Sales Invoice", name, "customer") for name in listed}, {self.consumer}
		)
		self.assertEqual(len(listed) + len(hidden), len(every))
		self.assertIn(f"Rows left out ({len(hidden)})", note)
		self.assertNotIn(other, note)
		totals = [row for row in rows if row.get("kind") != "invoice"]
		self.assertEqual(totals, [row for row in every_row if row.get("kind") != "invoice"])
		self.assertEqual(readable["where"], "MT")

	def test_declaration_rows_by_read_permission(self):
		other = submitted(
			"rights declaration other customer",
			self.small,
			"2026-06-10",
			self.business,
			"VAT Art 11 Box 2 Services EU business customer liable",
			[(SERVICE, 100)],
		)
		rows = [(SERVICE, 100)]
		own = submitted("rights own", self.small, "2026-06-10", self.consumer, SERVICES_11, rows)
		filters = {"company": self.small, "year": 2026, "show_invoices": 1}
		_columns, every_row, _note = vat_declaration_article_11_malta.execute(filters)
		frappe.set_user(limited_user(self.small, self.consumer, LIMITED_SMALL_USER))
		try:
			_columns, rows, note = vat_declaration_article_11_malta.execute(filters)
		finally:
			frappe.set_user("Administrator")
		listed = [row["voucher_no"] for row in rows if row.get("voucher_no")]
		hidden = [
			row["voucher_no"]
			for row in every_row
			if row.get("voucher_no") and row["voucher_no"] not in listed
		]
		self.assertIn(other, hidden)
		self.assertIn(own, listed)
		self.assertIn(f"Rows left out ({len(hidden)})", note)
		self.assertNotIn(other, note)
		totals = [row for row in rows if row.get("kind") != "invoice"]
		self.assertEqual(totals, [row for row in every_row if row.get("kind") != "invoice"])

	def test_names_in_the_note_of_the_report_by_read_permission(self):
		"""In 2027 a sale to a consumer in Italy exceeds the threshold. It and a sale marked Tax as Invoiced are not
		readable by the user limited to the consumer in Germany; the note counts them without their names."""
		user = limited_user(self.company, self.consumer)
		with rolled_back():
			other = ensure_customer("consumer_it")
			service = {SUPPLY_KIND_FIELD: TBE}

			def booked(tag, on, customer, category, amount, **fields):
				rows = [(SERVICE, amount, service)]
				return submitted(f"note {tag}", self.company, on, customer, category, rows, **fields)

			marked = {AS_INVOICED_FIELD: 1}
			crossing = booked("crossing", "2027-03-01", other, UNION, 10500)
			own = booked("own", "2027-04-01", self.consumer, UNION, 100)
			own_marked = booked("own marked", "2027-04-02", self.consumer, BOX_1, 100, **marked)
			other_marked = booked("other marked", "2027-04-03", other, BOX_1, 100, **marked)
			filters = {"company": self.company, "year": 2027}
			_columns, _rows, every = place_of_supply_threshold_malta.execute(filters)
			frappe.set_user(user)
			_columns, rows, note = place_of_supply_threshold_malta.execute(filters)
		expected = f"{BOX_1} (expected {UNION})"
		self.assertIn(f"Exceeded on 2027-03-01 by {crossing}:", every)
		self.assertIn(f"Sales to check (4): {crossing}, {own}, {own_marked}, {other_marked}.", every)
		self.assertIn(f"Tax as Invoiced (2): {own_marked} {expected}, {other_marked} {expected}.", every)
		self.assertNotIn("not readable by the user", every)
		self.assertIn("Rows left out (2)", note)
		self.assertIn("Exceeded on 2027-03-01 by an invoice not readable by the user:", note)
		self.assertIn(f"Sales to check (4): {own}, {own_marked} and 2 not readable by the user.", note)
		self.assertIn(f"Tax as Invoiced (2): {own_marked} {expected} and 1 not readable by the user.", note)
		self.assertEqual([row["voucher_no"] for row in rows if row.get("voucher_no")], [own, own_marked])
		for name in (crossing, other_marked):
			self.assertNotIn(name, note)

	def test_names_in_the_note_of_the_declaration_by_read_permission(self):
		"""In 2027 an invoice without a category, a service to a business in another Member State without a
		registration under Article 12, and a draft, each for a readable and for another customer."""
		user = limited_user(self.small, self.consumer, LIMITED_SMALL_USER)
		names = {}
		with rolled_back():
			for customer in (self.consumer, self.business):

				def booked(make, tag, category, customer=customer):
					return make(
						f"note {tag} {customer}",
						self.small,
						"2027-03-01",
						customer,
						category,
						[(SERVICE, 100)],
						**{AS_INVOICED_FIELD: 1},
					)

				names[customer] = (
					booked(submitted, "no category", None),
					booked(submitted, "EU service", SERVICES_EU_11),
					booked(invoice, "draft", SERVICES_11).name,
				)
			filters = {"company": self.small, "year": 2027}
			_columns, _rows, every = vat_declaration_article_11_malta.execute(filters)
			frappe.set_user(user)
			_columns, _rows, note = vat_declaration_article_11_malta.execute(filters)
		labels = (
			"without a tax category of an Article 11 company:",
			"not in the declaration until submitted:",
			"lists none on the date of:",
		)
		own, other = names[self.consumer], names[self.business]
		for label, position in zip(labels, (0, 2, 1), strict=True):
			with self.subTest(label):
				self.assertIn(f"{label} {own[position]}, {other[position]}.", every)
				self.assertIn(f"{label} {own[position]} and 1 not readable by the user.", note)
		for name in other:
			self.assertNotIn(name, note)

	def test_messages_of_missing_and_not_covered_name_no_line(self):
		tbe = {"item_code": SERVICE, "kind": TBE}
		probe = sale.treatment(self.company, "2026-04-01", self.consumer, [{**tbe, "amount": 0}])
		room = probe["threshold"]["amount"] - probe["threshold"]["total"]
		first = {"item_code": SERVICE, "amount": 10}
		answers = {
			"missing fact": (
				sale.treatment(
					self.company,
					"2026-04-01",
					{"business": 0},
					[first, {"item_code": GOODS_ITEM, "amount": 10}],
					facts={"dispatched": 1},
				),
				"missing",
				"transport_end",
			),
			"net amount": (
				sale.treatment(
					self.company,
					"2026-04-01",
					self.consumer,
					[first, {**tbe, "amount": round(room * 1.185, 2)}],
					amounts_include_vat=1,
				),
				"missing",
				sale.NET_AMOUNT,
			),
			"exemption": (
				sale.treatment(
					self.company, "2026-04-01", self.consumer, [first, {"item_code": ZERO, "amount": 50}]
				),
				"missing",
				"exemption",
			),
			"not covered": (
				sale.treatment(
					self.company,
					"2026-04-01",
					self.consumer,
					[first, {"item_code": SERVICE, "amount": 10, "service_rule": PASSENGERS_ACROSS}],
				),
				"not_covered",
				None,
			),
		}
		for origin, (answer, key, field) in answers.items():
			with self.subTest(origin):
				(entry,) = answer[key]
				self.assertEqual((entry["line"], entry.get("field")), (1, field))
				self.assertTrue(entry["message"])
				self.assertNotRegex(entry["message"], r"(?i)\b(line|row)s? \d")

	def test_consolidated_invoice_in_the_report(self):
		doc = invoice(
			"consolidated from POS", self.company, "2026-07-01", self.consumer, None, [(SERVICE, 100)]
		)
		if doc.docstatus == 0:
			# ERPNext computes no line values of a consolidated invoice; they come from the draft saved without the
			# mark, as from the POS Invoices of a closing entry.
			doc.is_consolidated = 1
			doc.flags.is_consolidated = True
			doc.submit()
		_columns, rows, note = place_of_supply_threshold_malta.execute(
			{"company": self.company, "year": 2026, "show_invoices": 0}
		)
		self.assertNotIn(doc.name, [row.get("voucher_no") for row in rows])
		self.assertNotIn(doc.name, note)
		_columns, rows, _note = place_of_supply_threshold_malta.execute(
			{"company": self.company, "year": 2026, "show_invoices": 1}
		)
		row = next(row for row in rows if row.get("voucher_no") == doc.name)
		self.assertEqual((row["place"], row["category"]), ("Malta", ""))
		self.assertEqual(row["check"], "category not checked: consolidated from POS Invoices")

	def test_capital_assets_outside_malta_under_article_11(self):
		"""An invoice of a fixed-asset line of 300 and a line of 100 of another Item at each place outside Malta, in
		2024 and in 2025: the category of the place fits both lines, the box holds 400, the turnover counts the line
		of 100 in 2024 only, the OSS return lists the invoice with 400, and the recapitulative statement in 2024."""
		company = assets_company()
		abroad = ensure_customer("business_us")
		places = {
			GOODS_OUTSIDE: (
				self.consumer,
				ASSET_ITEM,
				GOODS_ITEM,
				{PLACE_COUNTRY_FIELD: "Italy"},
				{"place_country": "IT"},
			),
			SERVICES_OUTSIDE_11: (abroad, IP_ITEM, SERVICE, {}, {}),
			SERVICES_EU_11: (self.business, IP_ITEM, SERVICE, {}, {}),
			GOODS_OUTSIDE_UNION: (
				self.consumer,
				ASSET_ITEM,
				GOODS_ITEM,
				{DISPATCHED_FIELD: 1, TRANSPORT_END_FIELD: "Germany"},
				{"dispatched": 1, "transport_end": "DE"},
			),
		}
		for year, counted in ((2024, 100), (2025, 0)):
			on = f"{year}-03-04"
			booked = {}
			for category, (customer, asset_item, plain_item, fields, facts) in places.items():
				tag = f"asset outside {year} {category}"
				held = {"asset": ensure_asset(tag, company, asset_item, f"{year - 1}-01-15")}
				booked[category] = submitted(
					tag,
					company,
					on,
					customer,
					category,
					[(asset_item, 300, held), (plain_item, 100)],
					**fields,
				)
				answer = sale.treatment(
					company,
					on,
					customer,
					[{"item_code": asset_item, "amount": 300}, {"item_code": plain_item, "amount": 100}],
					facts=facts,
				)
				with self.subTest(year=year, category=category):
					self.assertEqual(answer["registration"]["article"], registration.ARTICLE_11)
					self.assertEqual([row["tax_category"] for row in answer["lines"]], [category, category])
					self.assertEqual(len(answer["invoices"]), 1)
			_columns, rows, _note = place_of_supply_threshold_malta.execute(
				{"company": company, "year": year, "show_invoices": 1}
			)
			checked = {
				row["voucher_no"]: (row["expected"], row["check"]) for row in rows if row.get("voucher_no")
			}
			for category, name in booked.items():
				self.assertEqual(checked[name], (category, "ok"), (year, category))
			_columns, rows, _note = vat_declaration_article_11_malta.execute(
				{"company": company, "year": year, "show_invoices": 1}
			)
			by_key = {row["key"]: row for row in rows if row.get("key")}
			listed = {row["voucher_no"]: row for row in rows if row.get("voucher_no")}
			for name in booked.values():
				self.assertEqual((listed[name]["amount"], listed[name]["capital_assets"]), (400, 300), year)
			self.assertEqual((by_key["box_1"]["amount"], by_key["box_2"]["amount"]), (800, 800), year)
			tested = f"turnover_{year}-03-31" if year == 2024 else f"turnover_{year}-12-31"
			self.assertEqual(by_key[tested]["amount"], counted * len(places), year)
			documents = declaration_books.documents(company, date(year, 1, 1), date(year, 12, 31))
			version = rules.small_enterprise(date(year, 12, 31))
			self.assertEqual(sorted(document.name for document in documents), sorted(booked.values()))
			for document in documents:
				self.assertEqual(document.capital_assets, 30000, document.name)
				self.assertEqual(declaration.turnover_amount(document, version), counted * 100, document.name)
			quarter = (date(year, 1, 1), date(year, 3, 31))
			supplies = {
				s.name: (s.goods, s.services) for s in recap_books.invoice_supplies(company, *quarter)
			}
			# From 2025 the statement lists sales of an Article 10 registration only (VAT Act art. 30(2), Act XXXVIII
			# of 2024).
			listed_services = {booked[SERVICES_EU_11]: (0, 40000)} if year == 2024 else {}
			self.assertEqual(supplies, listed_services, year)
			union = {s.name: (s.state, s.net) for s in oss_books.union_sales(company, *quarter)}
			self.assertEqual(union, {booked[GOODS_OUTSIDE_UNION]: ("DE", 40000)}, year)
