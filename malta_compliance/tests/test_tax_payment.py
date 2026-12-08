"""Integration tests of "Record Payment" of the report "Tax Payments Malta" (tax/payment.py) on a test site: the
Journal Entry with the kind on each row, the reports reading the kinds, the match with a bank statement line, a
payment made in the following year, the saved Malta Tax Year and the checks. The taxpayer is the one of
test_taxpayer under another name, with its own company; all figures are invented.

Run: bench --site <test site> run-tests --module malta_compliance.tests.test_tax_payment
"""

import unittest

import frappe

from malta_compliance.malta_compliance.report.tax_payments_malta import tax_payments_malta
from malta_compliance.setup.company import ensure_bank
from malta_compliance.setup.vat import account
from malta_compliance.tax import books, payment
from malta_compliance.tax import taxpayer as taxpayer_record
from malta_compliance.tax import year as tax_year
from malta_compliance.tests.test_tax_year import journal, make_company

TAXPAYER = "MC Pay Test Payer"
BANK = {"bank": "MC Pay Test Bank", "account_name": "MC Pay Test Current", "account_number": "1180"}


def report(company: str, year: int, as_of: str) -> list[dict]:
	taxpayer_record.clear_cache()
	return tax_payments_malta.execute({"company": company, "year": year, "as_of": as_of})[1]


def row(rows: list[dict], key: str) -> dict:
	return next(r for r in rows if r.get("pay_key") == key)


def entry_rows(name: str) -> list[tuple]:
	doc = frappe.get_doc("Journal Entry", name)
	return sorted(
		(
			r.account.split(" - ")[0],
			r.debit_in_account_currency,
			r.credit_in_account_currency,
			r.get(books.KIND_FIELD) or "",
		)
		for r in doc.accounts
	)


def clean(company: str) -> None:
	"""Cancels the statement lines and payment entries of earlier runs and deletes the taxpayer's records."""
	for doctype, filters in (
		("Bank Transaction", {"company": company, "docstatus": 1}),
		("Journal Entry", {"company": company, "docstatus": 1, "user_remark": ["like", "Tax Payments Malta:%"]}),
	):
		for name in frappe.get_all(doctype, filters=filters, pluck="name"):
			frappe.get_doc(doctype, name).cancel()
	for doctype in ("Malta Tax Year", "Malta Taxpayer"):
		for name in frappe.get_all(doctype, filters={"name": ["like", f"{TAXPAYER}%"]}, pluck="name"):
			frappe.delete_doc(doctype, name, force=True)


class TestTaxPayment(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		cls.company = make_company("MTP")
		cls.bank = ensure_bank(cls.company, BANK)
		cls.bank_account = frappe.db.get_value("Bank Account", {"account": cls.bank})
		cls.drawings = account(cls.company, "3200")
		clean(cls.company)
		journal("pay income", cls.company, "2025-03-31", "3200", "4100", 60000)
		frappe.get_doc(
			{
				"doctype": "Malta Taxpayer",
				"taxpayer_name": TAXPAYER,
				"status": "Married",
				"self_year_of_birth": 1958,
				"self_occupied_from": "2022-03-01",
				"spouse_name": "MC Pay Test Spouse",
				"companies": [{"company": cls.company, "person": "Self"}],
				"returns": [
					{
						"basis_year": "2023",
						"self_net_profit": 20000,
						"chargeable_income": 20000,
						"tax_charged": 3000,
					},
					{
						"basis_year": "2024",
						"self_net_profit": 35000,
						"spouse_net_profit": 16000,
						"chargeable_income": 51000,
						"tax_charged": 6000,
						"provisional_tax_paid": 1000,
					},
				],
			}
		).insert()

	def setUp(self):
		frappe.set_user("Administrator")

	def test_1_rows_carry_key_and_company(self):
		rows = report(self.company, 2025, "2025-04-01")
		keys = {r["pay_key"] for r in rows if r.get("pay_key")}
		self.assertEqual(
			keys,
			{"settlement", "pt:1", "pt:2", "pt:3"}
			| {f"class2:{person}:{n}" for person in ("Self", "Spouse") for n in (1, 2, 3)},
		)
		self.assertEqual(row(rows, "pt:1")["pay_company"], self.company)
		self.assertEqual(row(rows, "class2:Self:1")["pay_company"], self.company)
		self.assertIsNone(row(rows, "class2:Spouse:1")["pay_company"])
		self.assertNotIn("pay_key", rows[-1])
		accounts = payment.payment_accounts(self.company)
		self.assertIn(self.bank, accounts["accounts"])
		self.assertEqual(accounts["accounts"][-1], self.drawings)

	def test_2_instalment_paid_from_drawings(self):
		result = payment.record(self.company, 2025, [{"key": "pt:1", "amount": 600}], self.drawings, "2025-04-28")
		self.assertEqual((result["bank_transaction"], result["malta_tax_year"]), (None, None))
		name = result["journal_entry"]
		self.assertEqual(frappe.db.get_value("Journal Entry", name, "voucher_type"), "Journal Entry")
		self.assertEqual(
			entry_rows(name), [("3200", 0, 600, ""), ("3210", 600, 0, tax_year.PROVISIONAL_TAX)]
		)
		self.assertEqual((row(report(self.company, 2025, "2025-05-01"), "pt:1")["open"]), 0)

	def test_3_two_kinds_on_3210_and_a_partial_instalment(self):
		result = payment.record(
			self.company,
			2025,
			[{"key": "settlement", "amount": 5000}, {"key": "pt:2", "amount": 400}],
			self.drawings,
			"2025-06-28",
		)
		name = result["journal_entry"]
		self.assertEqual(
			entry_rows(name),
			[
				("3200", 0, 5400, ""),
				("3210", 400, 0, tax_year.PROVISIONAL_TAX),
				("3210", 5000, 0, tax_year.SETTLEMENT_PRECEDING),
			],
		)
		booked = {(p.amount, p.kind) for p in books.payments([self.company], "2025-06-28", "2025-06-28")}
		self.assertEqual(booked, {(400, tax_year.PROVISIONAL_TAX), (5000, tax_year.SETTLEMENT_PRECEDING)})
		rows = report(self.company, 2025, "2025-07-01")
		self.assertEqual((row(rows, "settlement")["paid"], row(rows, "settlement")["open"]), (5000, 0))
		self.assertEqual((row(rows, "pt:2")["paid"], row(rows, "pt:2")["open"]), (400, 500))

	def test_4_bank_payment_matched_with_its_statement_line(self):
		line = frappe.get_doc(
			{
				"doctype": "Bank Transaction",
				"date": "2025-09-02",
				"company": self.company,
				"bank_account": self.bank_account,
				"currency": "EUR",
				"withdrawal": 1652.43,
				"description": "MC pay test transfer",
			}
		).insert()
		line.submit()
		result = payment.record(
			self.company,
			2025,
			[{"key": "pt:2", "amount": 500}, {"key": "class2:Self:1", "amount": 1152.43}],
			self.bank,
			"2025-08-29",
			reference="SSC PT test",
		)
		name = result["journal_entry"]
		entry = frappe.get_doc("Journal Entry", name)
		self.assertEqual(
			(entry.voucher_type, entry.cheque_no, str(entry.cheque_date)),
			("Bank Entry", "SSC PT test", "2025-08-29"),
		)
		self.assertEqual(
			entry_rows(name),
			[
				("1180", 0, 1652.43, ""),
				("3210", 500, 0, tax_year.PROVISIONAL_TAX),
				("3220", 1152.43, 0, tax_year.CLASS2),
			],
		)
		self.assertEqual(result["bank_transaction"], line.name)
		line.reload()
		self.assertEqual((line.status, line.unallocated_amount), ("Reconciled", 0))
		rows = report(self.company, 2025, "2025-09-15")
		self.assertEqual((row(rows, "pt:2")["open"], row(rows, "class2:Self:1")["open"]), (0, 0))

	def test_5_payment_in_the_following_year(self):
		result = payment.record(
			self.company,
			2025,
			[{"key": "class2:Self:2", "amount": 1152.43}, {"key": "class2:Self:3", "amount": 1220.22}],
			self.drawings,
			"2026-01-12",
		)
		self.assertEqual(
			entry_rows(result["journal_entry"]),
			[("3200", 0, 2372.65, ""), ("3220", 2372.65, 0, tax_year.CLASS2_PRECEDING)],
		)
		rows = report(self.company, 2025, "2026-01-31")
		self.assertEqual([row(rows, f"class2:Self:{n}")["open"] for n in (1, 2, 3)], [0, 0, 0])
		self.assertEqual(row(rows, "class2:Self:3")["paid"], 1220.22)
		later = report(self.company, 2026, "2026-01-31")
		self.assertEqual(sum(r["paid"] for r in later if r.get("pay_key", "").startswith("class2:Self")), 0)

	def test_6_saved_year_lists_the_payment(self):
		doc = frappe.get_doc(
			{
				"doctype": "Malta Tax Year",
				"taxpayer": TAXPAYER,
				"basis_year": "2026",
				"status": "Married",
				"companies": [{"company": self.company, "person": "Self"}],
				"self_class2_base_entered": 1,
				"self_class2_base": 35000,
			}
		).insert()
		try:
			due = row(report(self.company, 2026, "2026-04-01"), "class2:Self:1")["open"]
			result = payment.record(
				self.company, 2026, [{"key": "class2:Self:1", "amount": due}], self.drawings, "2026-04-20"
			)
			self.assertEqual(result["malta_tax_year"], doc.name)
			doc.reload()
			listed = [p for p in doc.payments if p.voucher_no == result["journal_entry"]]
			self.assertEqual(
				[(p.kind, p.person, p.amount) for p in listed], [(tax_year.CLASS2, "Self", due)]
			)
			self.assertEqual(row(report(self.company, 2026, "2026-04-21"), "class2:Self:1")["open"], 0)
		finally:
			frappe.delete_doc("Malta Tax Year", doc.name, force=True)

	def test_7_checks(self):
		def attempt(message, rows, paid_from=None, date="2025-12-15", year=2025):
			with self.assertRaisesRegex(frappe.ValidationError, message):
				payment.record(self.company, year, rows, paid_from or self.drawings, date)

		attempt("Choose at least one payment", [])
		attempt("is not open in the report", [{"key": "pt:9", "amount": 1}])
		attempt("is not open in the report", [{"key": "pt:1", "amount": 1}])  # paid in full
		attempt("must be positive", [{"key": "pt:3", "amount": 0}])
		attempt("no company of this person", [{"key": "class2:Spouse:1", "amount": 1}])
		attempt("Paid From must be", [{"key": "pt:3", "amount": 1}], paid_from=account(self.company, "4100"))
		attempt("payment date in 2025 or 2026", [{"key": "pt:3", "amount": 1}], date="2027-01-05")
		attempt("payment date in 2026;", [{"key": "settlement", "amount": 1}], date="2027-01-05", year=2026)
		self.assertFalse(
			frappe.db.exists(
				"Journal Entry",
				{"company": self.company, "docstatus": 1, "posting_date": ["in", ["2025-12-15", "2027-01-05"]]},
			)
		)
