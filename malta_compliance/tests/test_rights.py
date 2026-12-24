"""Integration tests of the rights of the user (rights.py) on a test site: every report, whitelisted method and list of
the app read by a user limited to one of two companies of a Malta Taxpayer, by a user limited to both, by one without a
limit, and by one limited to some customers, suppliers and asset categories as well. The companies carry the same kinds
of documents with other amounts and are created once per site. All figures and names are invented.

Run: bench --site <test site> run-tests --module malta_compliance.tests.test_rights
"""

import json
import re
import unittest
from collections import defaultdict
from contextlib import contextmanager
from datetime import date
from unittest import mock

import frappe
from frappe import client, share
from frappe.desk import calendar, reportview, search
from frappe.desk.form import load
from frappe.desk.form.save import savedocs
from frappe.desk.query_report import run
from frappe.model.base_document import get_controller

from malta_compliance import rights
from malta_compliance.malta_compliance.doctype.malta_tax_year import malta_tax_year
from malta_compliance.obligations import books, rules
from malta_compliance.setup import oss as oss_setup
from malta_compliance.setup.company import ensure_bank, setup_company
from malta_compliance.setup.vat import EVIDENCE_FIELD, account, setup_vat
from malta_compliance.tax import payment
from malta_compliance.tax import taxpayer as taxpayer_record
from malta_compliance.tests import test_capital_allowances as assets
from malta_compliance.tests import test_oss_books as union
from malta_compliance.tests import test_recap_books as recapitulative
from malta_compliance.tests import test_vat_registration as small
from malta_compliance.tests.test_sale_books import rolled_back
from malta_compliance.tests.test_tax_year import journal
from malta_compliance.vat import oss_books, recap_books, registration, sale, settlement
from malta_compliance.vat import rules as vat_rules
from malta_compliance.vat.oss_rules import SERVICES

OWN, OTHER, PAYER = "MC Test Rights Own", "MC Test Rights Other", "MC Test Rights Payer"
OTHER_SUPPLIER = "MC Test Rights Supplier"
# A taxpayer without a company, created inside a test.
MINE = "MC Test Rights Mine"
# User: the values of its User Permissions per DocType.
USERS = {
	"mc.rights.every@example.com": {},
	"mc.rights.limited@example.com": {"Company": [OWN]},
	"mc.rights.both@example.com": {"Company": [OWN, OTHER]},
	"mc.rights.names@example.com": {
		"Company": [OWN],
		"Customer": [recapitulative.CUSTOMERS["DE"][0]],
		"Supplier": [OTHER_SUPPLIER],
		"Asset Category": [assets.SOFTWARE],
	},
}
EVERY, LIMITED, BOTH, NAMES = USERS
# Reports with the filter Company, without those reading a Malta Taxpayer.
COMPANY_REPORTS = {
	"VAT Return Malta": {"year": 2026, "period": "Jul-Sep", "show_invoices": 1},
	"OSS Return Malta": {"year": 2026, "quarter": "Q3", "show_invoices": 1},
	"Recapitulative Statement Malta": {"year": 2026, "period": "Q3", "show_invoices": 1},
	"Place of Supply Threshold Malta": {"year": 2026, "show_invoices": 1},
	"VAT Declaration Article 11 Malta": {"year": 2025, "show_invoices": 1},
	"VAT Article 12 Malta": {"year": 2025},
	"Capital Allowances Malta": {"fiscal_year": "2026"},
}
CALENDAR = {"year": 2026, "show_done": 1}
PAYMENTS = {"year": 2025, "as_of": "2026-07-01"}
TAXPAYER_REPORTS = {"Tax Calendar Malta": CALENDAR, "Tax Payments Malta": PAYMENTS}
YEAR_REPORTS = (
	"Income Tax Computation Malta",
	"Provisional Tax Malta",
	"Social Security Contributions Malta",
)
# Child DocType and parent of the rows with figures or companies of a taxpayer.
ROWS = (
	("Malta Tax Year Company", "Malta Taxpayer"),
	("Malta Taxpayer Return", "Malta Taxpayer"),
	("Malta Tax Year Company", "Malta Tax Year"),
	("Malta Tax Year Item", "Malta Tax Year"),
	("Malta Tax Year Payment", "Malta Tax Year"),
)
# DocTypes with figures of a company, and their rows.
RECORDS = (
	"Malta Taxpayer",
	"Malta Tax Year",
	books.DECLARATION,
	registration.DOCTYPE,
	recap_books.ENTRY_DOCTYPE,
)
RECORD_ROWS = (*dict.fromkeys(child for child, _parent in ROWS), "Malta VAT Registration Period")
# Rows of the app in documents of ERPNext: the document, the field and the values of a row.
DOCUMENT_ROWS = {
	"Malta Location Evidence": (
		"Sales Invoice",
		EVIDENCE_FIELD,
		{"evidence": "Billing address", "country": "Germany", "provided_by": "Customer"},
	),
	"Malta Asset Business Use": (
		"Asset",
		"mc_business_use_years",
		{"fiscal_year": "2026", "business_use": 60},
	),
}
# Figures of the taxpayer: tax, chargeable income and net profit of the filed year.
FIGURES = ("6006", "44362", "35353")
# Link options naming the owner of the figures.
LINKED = ("Company", "Malta Taxpayer")


def make_books(name: str, abbr: str, number: str, factor: int) -> None:
	"""The company with documents of Articles 11 and 12 in 2025, and of Article 10 and the Union scheme in 2026; the
	amounts are multiplied by factor."""
	setup_company(
		company_name=name,
		abbr=abbr,
		vat_article=11,
		tax_id=number,
		fiscal_years=small.YEARS,
		vat_registered_from="2024-01-01",
		article_12_number=number,
		article_12_from="2024-01-01",
	)
	setup_vat(name, 10)
	record = registration.get(name)
	if not registration.rows(record, registration.ARTICLE_10):
		for row in record.registrations:
			row.to_date = "2025-12-31"
		for article in (registration.ARTICLE_10, registration.UNION_SCHEME):
			record.append(
				"registrations",
				{"article": article, "registration_number": number, "from_date": "2026-01-01"},
			)
		record.option_notified, record.option_from = "2025-11-01", "2026-01-01"
		record.save()
	bank = {"bank": "MC Test Rights Bank", "account_name": f"Rights {abbr}", "account_number": "1180"}
	ensure_bank(name, bank)
	small.sale(f"{abbr} s1", name, "2025-02-10", small.SERVICES_MALTA, 1001.11 * factor, "4100")
	small.purchase(f"{abbr} p1", name, "2025-03-10", small.STOCK, 101.11 * factor)
	small.purchase(f"{abbr} p2", name, "2025-04-10", small.A12_EU_SERVICES, 201.11 * factor)
	recapitulative.sale(f"{abbr} r1", name, "2026-07-10", "DE", {SERVICES: 401.11 * factor})
	recapitulative.sale(f"{abbr} r2", name, "2026-07-11", "AT", {SERVICES: 301.11 * factor})
	recapitulative.sale(f"{abbr} r3", name, "2026-07-12", "AT", {SERVICES: 501.11 * factor}, submit=False)
	union.sale(f"{abbr} u1", name, "2026-07-13", "FR", union.UNION, 601.11 * factor, 20)
	journal(f"{abbr} income", name, "2025-03-31", "3200", "4100", 30001.11 + 1000 * factor)
	journal(f"{abbr} provisional tax", name, "2025-04-20", "3210", "3200", 71.11 * factor)
	journal(f"{abbr} class 2", name, "2025-04-22", "3220", "3200", 81.11 * factor)
	if not frappe.db.exists("Asset", {"company": name}):
		assets.make_asset(name, assets.COMPUTER, 1201.11 * factor, "2026-01-15")
	if not frappe.db.exists(books.DECLARATION, {"company": name}):
		books.record_declaration(rules.VAT_RETURN, "2026-01-01", "2026-03-31", company=name)


def make_taxpayer() -> None:
	"""The Malta Taxpayer of both companies, its year 2024 saved as filed without company rows, its year 2025 saved
	with both companies, and its filed income tax return 2025."""
	if frappe.db.exists("Malta Taxpayer", PAYER):
		return
	companies = [{"company": OTHER, "person": "Self"}, {"company": OWN, "person": "Spouse"}]
	frappe.get_doc(
		{
			"doctype": "Malta Taxpayer",
			"taxpayer_name": PAYER,
			"status": "Married",
			"self_year_of_birth": 1970,
			"self_occupied_from": "2022-03-01",
			"spouse_name": "MC Test Rights Spouse",
			"spouse_year_of_birth": 1975,
			"spouse_occupied_from": "2022-05-01",
			"companies": companies,
			"returns": [
				{
					"basis_year": year,
					"self_net_profit": 35353,
					"spouse_net_profit": 9009,
					"chargeable_income": 44362,
					"tax_charged": 6006,
				}
				for year in ("2023", "2024")
			],
		}
	).insert()
	save_year("2024", filed=1)
	save_year("2025", companies=companies)
	books.record_declaration(
		rules.INCOME_TAX_RETURN, "2025-01-01", "2025-12-31", taxpayer=PAYER, reference="MC-RIGHTS-1"
	)


def save_year(basis_year: str, companies=(), filed: int = 0) -> str:
	"""The saved Malta Tax Year of the taxpayer; one marked filed carries figures and no company rows."""
	name = frappe.db.get_value("Malta Tax Year", {"taxpayer": PAYER, "basis_year": basis_year})
	doc = frappe.get_doc("Malta Tax Year", name) if name else frappe.new_doc("Malta Tax Year")
	doc.update({"taxpayer": PAYER, "basis_year": basis_year, "status": "Married", "filed": filed})
	doc.set("companies", list(companies))
	if filed:
		doc.update({"filed_tax": 6006, "filed_chargeable_income": 44362})
		doc.set("items", [{"kind": "Trade Profit or Loss", "person": "Self", "amount": 35353}])
	doc.save()
	return doc.name


def make_user(user: str, limits: dict[str, list[str]]) -> None:
	if frappe.db.exists("User", user):
		return
	roles = [{"role": role} for role in ("Accounts User", "Accounts Manager")]
	values = {"email": user, "first_name": user.split("@")[0], "send_welcome_email": 0, "roles": roles}
	frappe.get_doc({"doctype": "User", **values}).insert()
	for allow, allowed in limits.items():
		for value in allowed:
			limit = {"user": user, "allow": allow, "for_value": value, "apply_to_all_doctypes": 1}
			frappe.get_doc({"doctype": "User Permission", **limit}).insert()


@contextmanager
def limited(user: str, *limits: dict):
	"""Further User Permissions of the user inside the block; its other changes are rolled back as well."""
	try:
		with rolled_back():
			for values in limits:
				frappe.get_doc({"doctype": "User Permission", "user": user, **values}).insert()
			yield
	finally:
		frappe.clear_cache(user=user)


def make_own_taxpayer() -> dict[str, str]:
	"""A taxpayer without a company and its year 2023; the records readable by the user limited to the own company, by
	doctype."""
	frappe.get_doc({"doctype": "Malta Taxpayer", "taxpayer_name": MINE, "status": "Single"}).insert()
	year = {"doctype": "Malta Tax Year", "taxpayer": MINE, "basis_year": "2023", "status": "Single"}
	return {
		"Malta Taxpayer": MINE,
		"Malta Tax Year": frappe.get_doc(year).insert().name,
		books.DECLARATION: frappe.db.get_value(books.DECLARATION, {"company": OWN}),
		registration.DOCTYPE: OWN,
	}


def stored_values() -> dict[tuple[str, str], str]:
	"""The database rows of every record with figures of a company, by doctype and name."""
	return {
		(doctype, row.name): text_of(row)
		for doctype in (*RECORDS, *RECORD_ROWS, *DOCUMENT_ROWS)
		for row in frappe.db.sql(f"select * from `tab{doctype}`", as_dict=True)
	}


def identity(doctype: str, name: str) -> dict:
	"""The values by which Frappe takes a changed record for this one."""
	return {"name": name, "modified": str(frappe.db.get_value(doctype, name, "modified"))}


def write_calls(doctype: str, name: str, values: dict) -> dict:
	"""The methods of Frappe changing a record by its name, or saving a posted one, by label."""
	posted = json.dumps({"doctype": doctype, **identity(doctype, name), **values})
	field, value = next(iter(values.items()))
	event = json.dumps({"doctype": doctype, "name": name, field: value})
	return {
		"set_value": lambda: client.set_value(doctype, name, dict(values)),
		"bulk_update": lambda: bulk_update({"doctype": doctype, "docname": name, **values}),
		"update_event": lambda: calendar.update_event(event, json.dumps({"start": field, "end": field})),
		"save": lambda: client.save(posted),
		"savedocs": lambda: savedocs(posted, "Save"),
	}


def bulk_update(values: dict) -> None:
	"""client.bulk_update of one record. It returns the traceback of a refusal; the type is raised here."""
	for failed in client.bulk_update(json.dumps([values]))["failed_docs"]:
		raise (frappe.PermissionError if "PermissionError" in failed["exc"] else ValueError)(failed["exc"])


def report(name: str, filters: dict, company=None) -> dict:
	"""Rows, note and summary of the report as run by a script, without js_filters: Frappe checks no company."""
	filters = {**filters, "company": company} if company else filters
	result = run(name, filters=json.dumps(filters), ignore_prepared_report=True)
	return {key: result.get(key) for key in ("result", "message", "report_summary")}


def text_of(value) -> str:
	return json.dumps(value, default=str, ensure_ascii=False)


def named_in(text: str, names) -> list[str]:
	return sorted(name for name in names if re.search(re.escape(name) + r"(?![\w-])", text))


def documents_of(company: str) -> set[str]:
	"""The names of the documents of the company in the reports."""
	doctypes = ("Sales Invoice", "Purchase Invoice", "Journal Entry", "Asset", books.DECLARATION)
	return {
		name for doctype in doctypes for name in frappe.get_all(doctype, {"company": company}, pluck="name")
	}


def report_view(doctype: str, filters: dict, export: bool = False):
	"""The rows of the report view of the desk, or its CSV export."""
	fields = [f"`tab{doctype}`.`name`"]
	frappe.local.response = frappe._dict()
	frappe.local.form_dict = frappe._dict(
		doctype=doctype,
		fields=json.dumps(fields),
		filters=json.dumps(filters),
		start=0,
		page_length=50,
		order_by=f"`tab{doctype}`.`name` asc",
		view="Report",
	)
	if not export:
		return reportview.get()
	frappe.local.form_dict.update(
		file_format_type="CSV", title=doctype, csv_delimiter=",", csv_quoting=1, csv_decimal_sep="."
	)
	reportview.export_query()
	return str(frappe.local.response)


def list_calls(payer: str = PAYER) -> dict:
	"""The lists, counts and values of the records of the taxpayer, by label."""
	calls = {}
	for doctype in ("Malta Taxpayer", "Malta Tax Year", books.DECLARATION):
		filters = {"name" if doctype == "Malta Taxpayer" else "taxpayer": payer}
		calls |= {
			f"list {doctype}": lambda d=doctype, f=filters: client.get_list(d, fields=["*"], filters=f),
			f"count {doctype}": lambda d=doctype, f=filters: client.get_count(d, filters=f),
			f"value {doctype}": lambda d=doctype, f=filters: client.get_value(d, "name", filters=f),
			f"report view {doctype}": lambda d=doctype, f=filters: report_view(d, f),
			f"export {doctype}": lambda d=doctype, f=filters: report_view(d, f, export=True),
		}
	calls["link search"] = lambda: search.search_link("Malta Taxpayer", payer)
	calls["link search of the year"] = lambda: search.search_link("Malta Tax Year", payer)
	for child, parent in ROWS:
		calls[f"rows {child} of {parent}"] = lambda c=child, p=parent: client.get_list(
			c, fields=["*"], filters={"parent": ["like", f"{payer}%"], "parenttype": p}, parent=p
		)
	calls["child fields"] = lambda: client.get_list(
		"Malta Taxpayer", fields=["name", "returns.tax_charged"], filters={"name": payer}
	)
	calls["linked fields"] = lambda: client.get_list(
		"Malta Tax Year", fields=["name", "taxpayer.spouse_name"], filters={"taxpayer": payer}
	)
	calls["taxpayer by company"] = lambda: client.get_list(
		"Malta Taxpayer", filters=[["Malta Tax Year Company", "company", "=", OWN]]
	)
	return calls


class TestRights(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		frappe.set_user("Administrator")
		oss_setup.sync_rates()
		for doctype, name in (
			("Customer", small.CUSTOMER),
			("Supplier", small.SUPPLIER),
			("Supplier", OTHER_SUPPLIER),
		):
			small.ensure_party(doctype, name)
		recapitulative.ensure_items()
		union.ensure_item()
		make_books(OWN, "VRA", "MT11110001", 1)
		make_books(OTHER, "VRB", "MT22220002", 7)
		make_taxpayer()
		for user, limits in USERS.items():
			make_user(user, limits)
		frappe.db.commit()
		cls.years = {
			row.basis_year: row.name
			for row in frappe.get_all("Malta Tax Year", {"taxpayer": PAYER}, ["name", "basis_year"])
		}
		cls.declaration = frappe.db.get_value(books.DECLARATION, {"taxpayer": PAYER})
		cls.documents = {company: documents_of(company) for company in (OWN, OTHER)}

	def setUp(self):
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.set_user("Administrator")

	def answer(self, user: str, call):
		"""The answer of the call for the user, as text; the messages of the call are in frappe.local.message_log."""
		frappe.set_user(user)
		frappe.local.message_log = []
		frappe.local.response = frappe._dict(docs=[])
		try:
			return text_of(call())
		finally:
			frappe.set_user("Administrator")

	def refused(self, user: str, call, error=frappe.PermissionError) -> str:
		"""Asserts the refusal of the call; the text of the error and of the messages."""
		with self.assertRaises(error) as raised:
			self.answer(user, call)
		return f"{raised.exception} {frappe.local.message_log}"

	def test_reports_of_the_other_company_are_refused(self):
		for name, filters in {**COMPANY_REPORTS, **TAXPAYER_REPORTS}.items():
			for user in (LIMITED, NAMES):
				with self.subTest(name, user=user):
					text = self.refused(user, lambda n=name, f=filters: report(n, f, OTHER))
					self.assertEqual(named_in(text, self.documents[OTHER]), [])
				with self.subTest(name, user=user, company="lower case"):
					self.refused(user, lambda n=name, f=filters: report(n, f, OTHER.lower()))

	def test_reports_of_the_own_company_are_complete(self):
		for name, filters in COMPANY_REPORTS.items():
			every = self.answer("Administrator", lambda n=name, f=filters: report(n, f, OWN))
			self.assertNotEqual(named_in(every, self.documents[OWN]), [], name)
			for user in (EVERY, LIMITED, BOTH):
				with self.subTest(name, user=user):
					self.assertEqual(self.answer(user, lambda n=name, f=filters: report(n, f, OWN)), every)

	def test_company_not_found_and_not_readable(self):
		"""The refusal does not state whether a company of the name exists."""
		missing = "MC Test Rights Missing"
		for name, filters in {**COMPANY_REPORTS, **TAXPAYER_REPORTS}.items():
			with self.subTest(name):
				texts = []
				for company in (OTHER, missing):
					text = self.refused(LIMITED, lambda n=name, f=filters, c=company: report(n, f, c))
					texts.append(re.sub(r"'__frappe_exc_id': '\w+'", "", text.replace(company, "")))
				self.assertIn("not found or not readable by the user", texts[0])
				self.assertEqual(*texts)

	def test_company_filter_is_one_name(self):
		"""A list or a condition in the filter would select other companies in a query."""
		values = (["=", OTHER], ["!=", OWN], ["like", "%"], {"name": OTHER}, "", None)
		for name, filters in {**COMPANY_REPORTS, "Tax Payments Malta": PAYMENTS}.items():
			for value in values:
				with self.subTest(name, company=value):
					call = {**filters, "company": value}
					self.refused(LIMITED, lambda n=name, f=call: report(n, f), frappe.ValidationError)
		for value in values[:4]:
			with self.subTest("Tax Calendar Malta", company=value):
				call = {**CALENDAR, "company": value}
				self.refused(LIMITED, lambda f=call: report("Tax Calendar Malta", f), frappe.ValidationError)

	def test_tax_year_filter_is_one_name(self):
		"""A list or a condition in the filter would select another Malta Tax Year."""
		for value in (["like", f"{PAYER}%"], ["=", self.years["2025"]], {"taxpayer": PAYER}, "", None):
			for name in YEAR_REPORTS:
				for user in (EVERY, LIMITED):
					with self.subTest(name, year=value, user=user):
						filters = {"malta_tax_year": value}
						self.refused(user, lambda n=name, f=filters: report(n, f), frappe.ValidationError)

	def test_names_of_documents_not_readable(self):
		"""The user limited to one customer, supplier and asset category gets the same figures, and no name of
		another document of the company."""
		frappe.set_user(NAMES)
		readable = {
			name
			for doctype in ("Sales Invoice", "Purchase Invoice", "Journal Entry", "Asset")
			for name in frappe.get_list(doctype, {"company": OWN}, pluck="name", limit_page_length=0)
		}
		frappe.set_user("Administrator")
		hidden = self.documents[OWN] - readable - {frappe.db.get_value(books.DECLARATION, {"company": OWN})}
		for name, filters in COMPANY_REPORTS.items():
			with self.subTest(name):
				every = self.answer("Administrator", lambda n=name, f=filters: report(n, f, OWN))
				shown = self.answer(NAMES, lambda n=name, f=filters: report(n, f, OWN))
				self.assertNotEqual(named_in(every, hidden), [])
				self.assertEqual(named_in(shown, hidden), [])
				self.assertIn("Rows left out (", shown)
				self.assertNotIn("not readable by the user", every)
				figures = [
					[row for row in json.loads(text)["result"] if named_in(text_of(row), hidden) == []]
					for text in (every, shown)
				]
				self.assertEqual(*figures)
				self.assertEqual(*(json.loads(text)["report_summary"] for text in (every, shown)))

	def test_name_of_a_purchase_before_article_12(self):
		"""The error and the note of the calendar name the purchase only to a user able to read it."""
		invoice = frappe.db.get_value(
			"Purchase Invoice", {"company": OWN, "tax_category": small.A12_EU_SERVICES}
		)
		calls = {
			"report": lambda: report("VAT Article 12 Malta", {"year": 2025}, OWN),
			"calendar": lambda: report("Tax Calendar Malta", {"year": 2025, "show_done": 1}, OWN)["message"],
		}
		with mock.patch.object(vat_rules, "ARTICLE_12_SERVICES_RECEIVED_FROM", date(2025, 6, 1)):
			for user, shown in ((LIMITED, invoice), (NAMES, "a document not readable by the user")):
				texts = {
					"report": self.refused(user, calls["report"], frappe.ValidationError),
					"calendar": self.answer(user, calls["calendar"]),
				}
				for label, text in texts.items():
					with self.subTest(label, user=user):
						self.assertIn(f"{shown}: services dated 2025-04-10", text)
						self.assertEqual(named_in(text, [invoice]), [invoice] if user == LIMITED else [])

	def test_call_off_rows_without_a_voucher(self):
		"""The row of a Malta Recapitulative Entry not readable by the user is shown without its name and counted."""
		values = {"entry_type": recap_books.CALL_OFF, "posting_date": "2026-07-20"}
		filters = COMPANY_REPORTS["Recapitulative Statement Malta"]

		def statement():
			return report("Recapitulative Statement Malta", filters, OWN)

		with limited(EVERY):
			shown, hidden = (
				recapitulative.entry(f"VRA call-off {code}", OWN, vat_number=number, **values)
				for code, (_name, number) in recapitulative.CUSTOMERS.items()
			)
			self.assertNotIn("without a voucher", self.answer(EVERY, statement))
			limit = {"allow": recap_books.ENTRY_DOCTYPE, "for_value": shown, "apply_to_all_doctypes": 1}
			frappe.get_doc({"doctype": "User Permission", "user": EVERY, **limit}).insert()
			text = self.answer(EVERY, statement)
			self.assertEqual(named_in(text, [shown, hidden]), [shown])
			self.assertIn("Rows of the call-off stock without a voucher (1)", text)

	def test_names_in_the_refusal_of_a_settlement(self):
		draft = frappe.db.get_value("Sales Invoice", {"company": OWN, "docstatus": 0})
		filters = {"company": OWN, "year": 2026, "period": "Jul-Sep"}

		def settle():
			return settlement.create_settlement(filters, 0)

		self.assertIn(draft, self.refused("Administrator", settle, frappe.ValidationError))
		self.assertIn(draft, self.refused(LIMITED, settle, frappe.ValidationError))
		text = self.refused(NAMES, settle, frappe.ValidationError)
		self.assertNotIn(draft, text)
		self.assertIn("Drafts dated in the period: 1 not readable by the user.", text)

	def test_methods_with_the_other_company_are_refused(self):
		drawings = account(OTHER, "3200")
		key = [{"key": "pt:1", "amount": 1}]
		invoice = frappe.db.get_value("Sales Invoice", {"company": OTHER, "docstatus": 1})
		line = [{"item_code": recapitulative.ITEMS[SERVICES], "amount": 10}]
		period = {"company": OTHER, "year": 2026, "period": "Jul-Sep"}
		calls = {
			"payment_accounts": lambda: payment.payment_accounts(OTHER),
			"record": lambda: payment.record(OTHER, 2025, key, drawings, "2025-12-24"),
			"record, own company": lambda: payment.record(OWN, 2025, key, drawings, "2025-12-24"),
			"place_of_supply": lambda: oss_books.place_of_supply(OTHER, "2026-08-01", SERVICES, "DE"),
			"place_of_supply, invoice": lambda: oss_books.place_of_supply(
				OWN, "2026-08-01", SERVICES, "DE", against=invoice
			),
			"treatment": lambda: sale.treatment(OTHER, "2026-08-01", {"country": "DE"}, line),
			"download": lambda: recap_books.download(OTHER, 2026, "Q3"),
			"create_settlement": lambda: settlement.create_settlement(period, 0),
			"calendar_file": lambda: books.calendar_file(OTHER, 2026),
			"record_declaration": lambda: books.record_declaration(
				rules.VAT_RETURN, "2026-04-01", "2026-06-30", company=OTHER
			),
			"record_declaration, taxpayer": lambda: books.record_declaration(
				rules.INCOME_TAX_RETURN, "2024-01-01", "2024-12-31", taxpayer=PAYER
			),
			"taxpayer_defaults": lambda: malta_tax_year.taxpayer_defaults(PAYER, "2026"),
			"fetch_payments": lambda: frappe.get_doc("Malta Tax Year", self.years["2025"]).fetch_payments(),
			"fetch_payments, filed": lambda: frappe.get_doc(
				"Malta Tax Year", self.years["2024"]
			).fetch_payments(),
		}
		for label, call in calls.items():
			with self.subTest(label), rolled_back():
				text = self.refused(LIMITED, call)
				self.assertEqual(named_in(text, self.documents[OTHER] - {invoice}), [])

	def test_methods_with_the_own_company(self):
		line = [{"item_code": recapitulative.ITEMS[SERVICES], "amount": 10}]
		calls = {
			"payment_accounts": lambda: payment.payment_accounts(OWN),
			"place_of_supply": lambda: oss_books.place_of_supply(OWN, "2026-08-01", SERVICES, "DE"),
			"treatment": lambda: sale.treatment(OWN, "2026-08-01", {"country": "DE", "business": 0}, line),
			"download": lambda: recap_books.download(OWN, 2026, "Q3") or frappe.response["filecontent"],
		}
		for label, call in calls.items():
			every = self.answer("Administrator", call)
			for user in (EVERY, LIMITED):
				with self.subTest(label, user=user):
					self.assertEqual(self.answer(user, call), every)
		with rolled_back():
			name = self.answer(
				LIMITED,
				lambda: books.record_declaration(rules.VAT_RETURN, "2026-04-01", "2026-06-30", company=OWN),
			)
			self.assertTrue(frappe.db.exists(books.DECLARATION, json.loads(name)))

	def test_reports_of_the_taxpayer(self):
		"""The figures of the taxpayer cover both companies."""
		calls = {
			f"{name} {year}": lambda n=name, y=year: report(n, {"malta_tax_year": self.years[y]})
			for name in YEAR_REPORTS
			for year in self.years
		}
		calls |= {
			f"Tax Payments Malta {company}": lambda c=company: report("Tax Payments Malta", PAYMENTS, c)
			for company in (OWN, OTHER)
		}
		for label, call in calls.items():
			every = self.answer("Administrator", call)
			with self.subTest(label):
				self.assertEqual(self.answer(EVERY, call), every)
				self.assertEqual(self.answer(BOTH, call), every)
				self.refused(LIMITED, call)
		text = self.refused(LIMITED, calls[f"Tax Payments Malta {OWN}"])
		self.assertIn(f"The Malta Taxpayer of {OWN} is not readable by the user.", text)
		self.assertNotIn(OTHER, text)

	def test_reports_of_the_taxpayer_with_filed_years_only(self):
		"""Every year is saved as filed without company rows: the companies are listed in the taxpayer alone."""
		with rolled_back():
			for year in range(2021, 2028):
				save_year(str(year), filed=1)
			taxpayer_record.clear_cache()
			self.assertIn("6006", self.answer(EVERY, lambda: report("Tax Payments Malta", PAYMENTS, OWN)))
			self.refused(LIMITED, lambda: report("Tax Payments Malta", PAYMENTS, OWN))
			for name in YEAR_REPORTS:
				with self.subTest(name):
					filters = {"malta_tax_year": self.years["2024"]}
					self.refused(LIMITED, lambda n=name, f=filters: report(n, f))
		frappe.clear_document_cache("Malta Tax Year")
		taxpayer_record.clear_cache()

	def test_calendar_of_the_own_company(self):
		"""The income tax return is listed with its status and due date, without the names of the saved records; the
		payments of the taxpayer are left out."""

		def calendar(company=OWN):
			return report("Tax Calendar Malta", CALENDAR, company)

		every = self.answer("Administrator", calendar)
		self.assertEqual(self.answer(EVERY, calendar), every)
		self.assertEqual(self.answer(BOTH, calendar), every)
		self.assertIn(self.declaration, every)
		limited = self.answer(LIMITED, calendar)
		self.assertEqual(frappe.local.message_log, [])
		self.assertEqual(named_in(limited, [self.declaration, OTHER, *self.years.values()]), [])
		self.assertIn(f"Payments 2025 of {PAYER}: not readable by the user", limited)
		rows = {row["key"]: row for row in json.loads(limited)["result"]}
		returned = next(row for key, row in rows.items() if key.startswith(rules.INCOME_TAX_RETURN) and row["done"])
		self.assertEqual((returned["reference"], returned["declaration"], returned["prepare"]), ("", "", ""))
		self.assertEqual({row["company"] for row in rows.values() if row["amount"] is not None}, {OWN})
		left_out = {"reference", "declaration", "prepare"}
		for row in json.loads(every)["result"]:
			if row["key"] in rows:
				mine = rows[row["key"]]
				self.assertEqual({k for k in row if row[k] != mine[k]} - left_out, set(), row["key"])
			else:
				self.assertEqual((row["key"].split("|")[1], row["kind"] in rules.PAYMENTS), (PAYER, True))

	def test_calendar_without_a_company(self):
		def calendar():
			return report("Tax Calendar Malta", CALENDAR)

		every = self.answer("Administrator", calendar)
		self.assertEqual(self.answer(EVERY, calendar), every)
		limited = json.loads(self.answer(LIMITED, calendar))["result"]
		self.assertEqual({row["party"] for row in limited}, {OWN})
		for method in (books.to_do_count, books.overdue_count):
			with self.subTest(method.__name__):
				self.assertEqual(self.answer(EVERY, method), self.answer("Administrator", method))

	def test_calendar_file(self):
		def lines(company):
			books.calendar_file(company, 2026)
			content = frappe.response["filecontent"].decode("utf-8").split("\r\n")
			return [line for line in content if not line.startswith("DTSTAMP")]

		for company in (OWN, OTHER, None):
			with self.subTest(company=company):
				every = self.answer("Administrator", lambda c=company: lines(c))
				self.assertEqual(self.answer(EVERY, lambda c=company: lines(c)), every)
		self.assertNotIn(OTHER, self.answer(LIMITED, lambda: lines(OWN)))
		self.assertNotIn(OTHER, self.answer(LIMITED, lambda: lines(None)))

	def test_notice_of_payment_in_the_calendar(self):
		"""The task of a notice names the party and the Purchase Invoice only to a user able to read it."""
		invoice = frappe.db.get_value(
			"Purchase Invoice", {"company": OWN, "tax_category": small.A12_EU_SERVICES}
		)

		def labels():
			tasks, _ctx = books.shown(OWN, 2026, True, date(2026, 7, 1))
			return [task.label for task in tasks if task.kind == rules.ARTICLE_12_NOTICE]

		label = f"Notice of payment Article 12: {small.SUPPLIER}, {invoice}"
		self.assertEqual(json.loads(self.answer(LIMITED, labels)), [label])
		self.assertEqual(json.loads(self.answer(NAMES, labels)), ["Notice of payment Article 12"])

	def test_lists_of_the_taxpayer(self):
		"""A list gives the same records as the form: those with no company outside the limit of the user."""
		records = [PAYER, self.declaration, *self.years.values()]
		for label, call in list_calls().items():
			with self.subTest(label):
				every = self.answer("Administrator", call)
				self.assertEqual(self.answer(EVERY, call), every)
				self.assertEqual(self.answer(BOTH, call), every)
				limited = self.answer(LIMITED, call)
				self.assertEqual(named_in(limited, records), [])
				self.assertNotIn("6006", limited)
				if label.startswith("count"):
					self.assertGreater(int(every), 0)
					self.assertEqual(limited, "0")
				elif label != "rows Malta Tax Year Payment of Malta Tax Year":
					self.assertNotEqual(named_in(every, records), [])

	def test_files_of_the_taxpayer(self):
		"""The list of files leaves out those of a record not readable by the user, and is unchanged without a limit."""
		with rolled_back():
			own = make_own_taxpayer()
			records = {
				"other": [("Malta Taxpayer", PAYER), (books.DECLARATION, self.declaration)]
				+ [("Malta Tax Year", name) for name in self.years.values()],
				"own": [*own.items()],
			}
			names = defaultdict(set)
			for owner, attached in records.items():
				for number, (doctype, name) in enumerate(attached):
					file = {"file_name": f"mc-rights-{owner}-{number}.pdf", "is_private": 1}
					file |= {"file_url": f"https://example.com/{file['file_name']}"}
					names[owner].add(file["file_name"])
					frappe.get_doc(
						{"doctype": "File", "attached_to_doctype": doctype, "attached_to_name": name, **file}
					).insert()

			def files():
				rows = client.get_list(
					"File", ["file_name"], {"file_name": ["like", "mc-rights-%"]}, limit_page_length=0
				)
				return sorted(row.file_name for row in rows)

			for user in ("Administrator", EVERY, BOTH):
				with self.subTest(user=user):
					self.assertEqual(set(json.loads(self.answer(user, files))), names["own"] | names["other"])
			self.assertEqual(set(json.loads(self.answer(LIMITED, files))), names["own"])
			self.assertEqual(rights.file_conditions(EVERY), "")

	def test_shared_records_of_the_taxpayer(self):
		"""A record shared with the user is readable, and writable only when shared for writing."""
		shared = [
			("Malta Taxpayer", PAYER, {"spouse_name": "MC Test Rights Shared"}),
			*(("Malta Tax Year", name, {"pt_reduced": 0}) for name in self.years.values()),
			(books.DECLARATION, self.declaration, {"reference": "shared"}),
		]
		payments = {"Tax Payments Malta": lambda: report("Tax Payments Malta", PAYMENTS, OWN)}
		with rolled_back():
			for doctype, name, values in shared:
				with self.subTest(name):
					self.refused(LIMITED, lambda d=doctype, n=name: client.get(d, n))
					share.add(doctype, name, LIMITED, read=1)
					self.assertIn(name, self.answer(LIMITED, lambda d=doctype, n=name: client.get(d, n)))
					filters = {"name": name}
					listed = self.answer(LIMITED, lambda d=doctype, f=filters: client.get_list(d, filters=f))
					self.assertIn(name, listed)
					for label, call in write_calls(doctype, name, values).items():
						with self.subTest(name, method=label):
							self.refused(LIMITED, call)
					if doctype == "Malta Taxpayer":
						text = self.refused(LIMITED, payments["Tax Payments Malta"])
						self.assertIn(f"{self.years['2025']} is not readable by the user.", text)
					share.add(doctype, name, LIMITED, read=1, write=1)
					self.answer(LIMITED, lambda d=doctype, n=name, v=values: client.set_value(d, n, dict(v)))
			self.assertIn("6006", self.answer(LIMITED, payments["Tax Payments Malta"]))

	def other_records(self) -> dict[tuple[str, str], dict]:
		"""The records with figures of the other company, each with values making it one of the own company."""
		period = {"period_from": "2026-04-01", "period_to": "2026-06-30"}
		return {
			("Malta Taxpayer", PAYER): {"companies": []},
			("Malta Tax Year", self.years["2024"]): {"taxpayer": MINE},
			("Malta Tax Year", self.years["2025"]): {"taxpayer": MINE, "companies": []},
			(books.DECLARATION, self.declaration): {"taxpayer": MINE},
			(books.DECLARATION, frappe.db.get_value(books.DECLARATION, {"company": OTHER})): {
				"company": OWN,
				**period,
			},
			(registration.DOCTYPE, OTHER): {"company": OWN},
		}

	def assert_unchanged(self, call, error=frappe.PermissionError) -> None:
		"""Asserts the refusal of the call for the user limited to the own company, without figures of the taxpayer in
		the text and without a change of a stored record."""
		before = stored_values()
		text = self.refused(LIMITED, call, error)
		self.assertEqual(named_in(text, FIGURES), [])
		self.assertEqual(stored_values(), before)

	def test_changes_of_the_records_of_the_other_company(self):
		"""Each method gives values of the own company to a record of the other company."""
		with rolled_back():
			own = make_own_taxpayer()
			for (doctype, name), values in self.other_records().items():
				variants = {
					"values": values,
					"values and name": {**values, **identity(doctype, own[doctype])},
					"values as a new record": {**values, "__islocal": 1},
				}
				for variant, given in variants.items():
					calls = write_calls(doctype, name, given)
					for label in calls if variant == "values" else ("set_value", "bulk_update"):
						with self.subTest(label, record=name, given=variant):
							self.assert_unchanged(calls[label])
				refused = (frappe.PermissionError, frappe.ValidationError)
				with self.subTest("delete", record=name):
					self.assert_unchanged(lambda d=doctype, n=name: client.delete(d, n))
				for label, names in {
					"rename": (name, f"{name} new"),
					"merge into the own": (name, own[doctype]),
					"merge the own": (own[doctype], name),
				}.items():
					with self.subTest(label, record=name):
						merge = label != "rename"
						self.assert_unchanged(
							lambda d=doctype, n=names, m=merge: client.rename_doc(d, *n, merge=m), refused
						)

	def test_changes_of_the_rows_of_the_other_company(self):
		"""A row is neither moved to a record of the own company nor overwritten by a record posted with its name."""
		parents = {
			"Malta Taxpayer": PAYER,
			"Malta Tax Year": ["in", list(self.years.values())],
			registration.DOCTYPE: OTHER,
		}
		with rolled_back():
			own = make_own_taxpayer()
			rows = [
				(child, parent, row)
				for child, parent in (*ROWS, ("Malta VAT Registration Period", registration.DOCTYPE))
				for row in frappe.get_all(
					child, {"parenttype": parent, "parent": parents[parent]}, ["name", "parentfield"], limit=1
				)
			]
			found = {child for child, _parent, _row in rows}
			self.assertEqual(found, set(RECORD_ROWS) - {"Malta Tax Year Payment"})
			for child, parent, row in rows:
				values = json.loads(frappe.get_doc(child, row.name).as_json())
				moved = {**values, "parent": own[parent]}
				record = json.loads(frappe.get_doc(parent, own[parent]).as_json())
				record[row.parentfield] = [moved]
				calls = {
					"bulk_update": lambda c=child, r=row, p=own[parent]: bulk_update(
						{"doctype": c, "docname": r.name, "parent": p}
					),
					"save of the row": lambda m=moved: client.save(json.dumps(m)),
					"save of the own record": lambda r=record: client.save(json.dumps(r)),
				}
				for label, call in calls.items():
					with self.subTest(label, row=child, parent=parent):
						self.assert_unchanged(call)

	def test_changes_of_the_rows_of_the_app_in_documents(self):
		"""A row of the app in an invoice or asset of the other company is neither moved to an own document nor
		changed; one of the own company is changed."""
		with rolled_back():
			for child, (parent, field, values) in DOCUMENT_ROWS.items():
				documents = {
					company: frappe.db.get_value(parent, {"company": company, "docstatus": 1}, "name")
					for company in (OWN, OTHER)
				}
				rows = {}
				for company, name in documents.items():
					place = {"parenttype": parent, "parent": name, "parentfield": field, "idx": 9}
					row = frappe.get_doc({"doctype": child, **place, **values})
					row.name = frappe.generate_hash(length=10)
					row.db_insert()
					rows[company] = row.name
				moved = {"doctype": child, "docname": rows[OTHER], "parent": documents[OWN]}
				posted = {**json.loads(frappe.get_doc(child, rows[OTHER]).as_json()), "parent": documents[OWN]}
				for label, call in {
					"bulk_update": lambda m=moved: bulk_update(m),
					"save of the row": lambda p=posted: client.save(json.dumps(p)),
				}.items():
					with self.subTest(label, row=child):
						self.assert_unchanged(call)
				with self.subTest("own", row=child):
					self.answer(LIMITED, lambda c=child, r=rows[OWN]: bulk_update({"doctype": c, "docname": r, "idx": 8}))
					self.assertEqual(frappe.db.get_value(child, rows[OWN], "idx"), 8)

	def test_changes_of_the_own_records(self):
		with rolled_back():
			own = make_own_taxpayer()
			activity = frappe.db.get_value(registration.DOCTYPE, OWN, "activity")
			changes = {
				"Malta Taxpayer": {"self_year_of_birth": 1980},
				"Malta Tax Year": {"self_born_before_1962": 1},
				books.DECLARATION: {"reference": "changed"},
				registration.DOCTYPE: {"activity": activity},
			}
			for doctype, values in changes.items():
				for label in ("set_value", "bulk_update"):
					with self.subTest(label, record=own[doctype]):
						before = frappe.db.get_value(doctype, own[doctype], "modified")
						self.answer(LIMITED, write_calls(doctype, own[doctype], values)[label])
						self.assertNotEqual(frappe.db.get_value(doctype, own[doctype], "modified"), before)
				with self.subTest("savedocs", record=own[doctype]):
					posted = {**json.loads(frappe.get_doc(doctype, own[doctype]).as_json()), **values}
					self.answer(LIMITED, lambda p=posted: savedocs(json.dumps(p), "Save"))

	def test_controllers_of_the_records(self):
		"""Every DocType of the app with a link to a company or a taxpayer checks its stored record. Its rows do, and
		the rows of the app in documents of ERPNext."""
		metas = [
			frappe.get_meta(name)
			for name in frappe.get_all("DocType", {"module": "Malta Compliance", "issingle": 0}, pluck="name")
		]
		linked = {meta.name for meta in metas for field in meta.get_link_fields() if field.options in LINKED}
		found = {
			name
			for meta in metas
			for name in (meta.name, *(field.options for field in meta.get_table_fields()))
			if linked & {meta.name, *(field.options for field in meta.get_table_fields())}
		}
		self.assertEqual(found, {*RECORDS, *RECORD_ROWS})
		tables = {"fieldtype": ["like", "Table%"], "options": ["in", [meta.name for meta in metas]]}
		placed = set(frappe.get_all("Custom Field", tables, pluck="options"))
		self.assertEqual(placed, set(DOCUMENT_ROWS))
		for name in found | placed:
			with self.subTest(name):
				self.assertTrue(issubclass(get_controller(name), rights.Record))

	def test_company_of_two_taxpayers(self):
		"""The other taxpayer is named only to a user able to read it."""
		doc = {
			"doctype": "Malta Taxpayer",
			"taxpayer_name": MINE,
			"status": "Single",
			"companies": [{"company": OWN, "person": "Self"}],
		}
		with rolled_back():
			text = self.refused(EVERY, lambda: client.insert(doc), frappe.ValidationError)
			self.assertIn(f"Company {OWN} is listed by the Malta Taxpayer {PAYER}", text)
			text = self.refused(LIMITED, lambda: client.insert(doc), frappe.ValidationError)
			self.assertIn(f"Company {OWN} is listed by a Malta Taxpayer not readable by the user", text)
			self.assertNotIn(PAYER, text)

	def test_limit_for_one_document_type(self):
		"""A User Permission without "Apply To All Document Types" limits the documents of its type alone."""
		limit = {"allow": "Company", "for_value": OWN, "apply_to_all_doctypes": 0}
		records = [PAYER, *self.years.values()]

		def shown():
			return [
				name
				for doctype in ("Malta Taxpayer", "Malta Tax Year")
				for name in frappe.get_list(doctype, pluck="name", limit_page_length=0)
				if name in records and frappe.has_permission(doctype, "read", name)
			]

		def vat_return():
			return report("VAT Return Malta", COMPANY_REPORTS["VAT Return Malta"], OTHER)

		for doctype, readable in (
			("Sales Invoice", records),
			("Malta Taxpayer", []),
			("Malta Tax Year", [PAYER, self.years["2024"]]),
		):
			with self.subTest(doctype), limited(EVERY, {**limit, "applicable_for": doctype}):
				self.assertEqual(json.loads(self.answer(EVERY, shown)), readable)
				if doctype != "Sales Invoice":
					self.answer(EVERY, vat_return)

	def test_company_name_with_quote_and_percent_sign(self):
		company = "MC Test Rights 5% O'Neil"
		frappe.flags.ignore_chart_of_accounts = True
		try:
			with limited(EVERY):
				values = {"abbr": "VRQ", "default_currency": "EUR", "country": "Malta"}
				frappe.get_doc({"doctype": "Company", "company_name": company, **values}).insert()
				taxpayer = {"doctype": "Malta Taxpayer", "taxpayer_name": MINE, "status": "Single"}
				frappe.get_doc({**taxpayer, "companies": [{"company": company, "person": "Self"}]}).insert()
				frappe.get_doc(
					{"doctype": "Malta Tax Year", "taxpayer": MINE, "basis_year": "2025", "status": "Single"}
				).insert()
				books.record_declaration(rules.INCOME_TAX_RETURN, "2025-01-01", "2025-12-31", taxpayer=MINE)
				limit = {"allow": "Company", "for_value": company, "apply_to_all_doctypes": 1}
				frappe.get_doc({"doctype": "User Permission", "user": EVERY, **limit}).insert()
				self.assertIn(MINE, self.answer(EVERY, lambda: client.get("Malta Taxpayer", MINE)))
				other = list_calls()
				for label, call in list_calls(MINE).items():
					with self.subTest(label):
						names = [PAYER, self.declaration, *self.years.values()]
						self.assertEqual(named_in(self.answer(EVERY, other[label]), names), [])
						if label != "taxpayer by company":
							self.assertEqual(self.answer(EVERY, call), self.answer("Administrator", call))
		finally:
			frappe.flags.ignore_chart_of_accounts = False

	def test_forms_of_the_taxpayer(self):
		records = [
			("Malta Taxpayer", PAYER),
			*(("Malta Tax Year", name) for name in self.years.values()),
			(books.DECLARATION, self.declaration),
		]

		def form(doctype, name):
			frappe.local.response = frappe._dict(docs=[])
			load.getdoc(doctype, name)
			return [doc.name for doc in frappe.local.response.docs]

		for doctype, name in records:
			with self.subTest(name):
				for user in (EVERY, BOTH):
					shown = self.answer(user, lambda d=doctype, n=name: form(d, n))
					self.assertEqual(json.loads(shown), [name])
				self.refused(LIMITED, lambda d=doctype, n=name: form(d, n))
				self.refused(LIMITED, lambda d=doctype, n=name: client.get(d, n))

	def test_records_of_the_own_company(self):
		"""The declaration of the own company and a taxpayer without a company stay readable."""
		own = frappe.db.get_value(books.DECLARATION, {"company": OWN})
		other = frappe.db.get_value(books.DECLARATION, {"company": OTHER})
		with rolled_back():
			frappe.get_doc({"doctype": "Malta Taxpayer", "taxpayer_name": "MC Test Rights New"}).insert()
			frappe.set_user(LIMITED)
			declarations = frappe.get_list(books.DECLARATION, pluck="name", limit_page_length=0)
			self.assertIn(own, declarations)
			self.assertNotIn(other, declarations)
			self.assertTrue(frappe.has_permission(books.DECLARATION, "read", own))
			taxpayers = frappe.get_list("Malta Taxpayer", pluck="name", limit_page_length=0)
			self.assertIn("MC Test Rights New", taxpayers)
			self.assertNotIn(PAYER, taxpayers)
			self.assertTrue(frappe.has_permission("Malta Taxpayer", "read", "MC Test Rights New"))

	def test_hidden_names_in_a_text(self):
		"""A hidden name is not replaced inside the longer name of a readable document."""
		documents = [("Sales Invoice", name) for name in ("INV-1", "INV-1-1", "INV-2")]
		with mock.patch.object(rights, "readable", return_value={"INV-1-1"}):
			named = rights.Named(OWN, documents)
		self.assertEqual(named.hidden, {"INV-1", "INV-2"})
		hidden = "a document not readable by the user"
		self.assertEqual(named.text("INV-1, INV-1-1 and INV-2."), f"{hidden}, INV-1-1 and {hidden}.")
		self.assertEqual(named.listed(["INV-1", "INV-1-1", "INV-2"]), "INV-1-1 and 2 not readable by the user")
		self.assertEqual(rights.listed(["a", "b", "c"], limit=2), "a, b and 1 more")
		self.assertEqual(rights.listed([], 3), "3 not readable by the user")
