"""Recording tax payments from the report "Tax Payments Malta" (docs/income-tax.md): one submitted Journal Entry for
the rows paid together, debiting 3210 Income Tax Payments for provisional tax and the balance of the tax, or 3220
Social Security Contributions for Class 2, each row with its kind, and crediting the account paid from: a bank or
cash account of the company, or 3200 Drawings for a payment from private money. A payment for a year made in the
following year carries the kind for the preceding year. The entry is matched with the bank statement line of the
same amount when exactly one unreconciled line of the bank account lies within five days of the payment date, and a
saved Malta Tax Year of the payment's year lists it.
"""

import json
from datetime import timedelta

import frappe
from frappe import _
from frappe.utils import flt, getdate

from malta_compliance import rights
from malta_compliance.tax import books
from malta_compliance.tax import taxpayer as taxpayer_record
from malta_compliance.tax import year as tax_year

PAID_FROM_TYPES = ("Bank", "Cash")
MATCH_DAYS = 5

# Kinds of the report's rows by the first part of the key: account number, kind of a payment in the row's year and
# kind of a payment in the following year (None: not possible).
ROW_KINDS = {
	"pt": (books.INCOME_TAX_PAYMENTS, tax_year.PROVISIONAL_TAX, tax_year.PROVISIONAL_TAX_PRECEDING),
	"settlement": (books.INCOME_TAX_PAYMENTS, tax_year.SETTLEMENT_PRECEDING, None),
	"class2": (books.CLASS2_PAYMENTS, tax_year.CLASS2, tax_year.CLASS2_PRECEDING),
}


@frappe.whitelist()
def payment_accounts(company: str) -> dict:
	"""The accounts a tax payment of the company can be paid from, bank and cash accounts first and 3200 Drawings
	last, and the company's default bank account."""
	rights.check_company(company)
	accounts = frappe.get_all(
		"Account",
		filters={"company": company, "is_group": 0, "disabled": 0, "account_type": ["in", PAID_FROM_TYPES]},
		pluck="name",
		order_by="account_number, name",
	)
	drawings = frappe.db.get_value(
		"Account", {"company": company, "account_number": books.DRAWINGS, "is_group": 0, "disabled": 0}
	)
	default = frappe.get_cached_value("Company", company, "default_bank_account")
	return {
		"accounts": accounts + ([drawings] if drawings else []),
		"default": default if default in accounts else (accounts or [drawings])[0],
	}


@frappe.whitelist(methods=["POST"])
def record(company: str, year, rows, paid_from: str, posting_date, reference: str | None = None) -> dict:
	"""Books the payment of rows of the report "Tax Payments Malta" for the company and year. rows: [{"key", "amount"}]
	with the keys of the report's rows, all booked under the same company. Returns the Journal Entry, the matched
	Bank Transaction and the Malta Tax Year that lists the payment, each None where there is none."""
	from malta_compliance.malta_compliance.report.tax_payments_malta import tax_payments_malta

	year, posting_date = int(year), getdate(posting_date)
	rows = json.loads(rows) if isinstance(rows, str) else rows
	if not rows:
		frappe.throw(_("Choose at least one payment"))
	report = {
		row["pay_key"]: row
		for row in tax_payments_malta.execute({"company": company, "year": year, "as_of": posting_date})[1]
		if row.get("pay_key")
	}
	lines, labels, book_company = {}, [], None
	for given in rows:
		row = report.get(given.get("key"))
		if row is None or flt(row["open"], 2) <= 0:
			frappe.throw(_("The payment {0} is not open in the report; reload it").format(given.get("key")))
		if not row["pay_company"]:
			frappe.throw(
				_("{0} of {1}: no company of this person is listed in the Malta Taxpayer").format(
					row["payment"], row["person"]
				)
			)
		if book_company not in (None, row["pay_company"]):
			frappe.throw(
				_("Payments booked in {0} and in {1} are recorded separately").format(
					book_company, row["pay_company"]
				)
			)
		book_company = row["pay_company"]
		amount = flt(given.get("amount"), 2)
		if amount <= 0:
			frappe.throw(_("{0}: the amount must be positive").format(row["payment"]))
		number, kind = account_and_kind(given["key"], year, posting_date, row["payment"])
		key = (ledger_account(book_company, number), kind)
		lines[key] = flt(lines.get(key, 0) + amount, 2)
		label = row["payment"] if given["key"] == "settlement" else f"{row['payment']} {year}"
		labels.append(label + (f" ({row['person']})" if row["person"] else ""))

	source = check_paid_from(paid_from, book_company)
	total = flt(sum(lines.values()), 2)
	remark = "; ".join(labels)
	bank = source.account_type in PAID_FROM_TYPES
	bank_account = (
		frappe.db.get_value("Bank Account", {"account": paid_from, "company": book_company}) if bank else None
	)
	entry = frappe.get_doc(
		{
			"doctype": "Journal Entry",
			"voucher_type": "Bank Entry" if bank else "Journal Entry",
			"company": book_company,
			"posting_date": posting_date,
			"cheque_no": (reference or remark)[:140] if bank else None,
			"cheque_date": posting_date if bank else None,
			"user_remark": _("Tax Payments Malta: {0}").format(remark)
			+ (f"; {reference}" if reference and not bank else ""),
			"accounts": [
				*(
					{"account": account, "debit_in_account_currency": amount, books.KIND_FIELD: kind}
					for (account, kind), amount in lines.items()
				),
				{"account": paid_from, "credit_in_account_currency": total, "bank_account": bank_account},
			],
		}
	)
	entry.insert()
	entry.submit()
	return {
		"journal_entry": entry.name,
		"bank_transaction": match_bank_line(entry, bank_account, total) if bank_account else None,
		"malta_tax_year": list_in_saved_year(company, entry, lines),
	}


def account_and_kind(key: str, year: int, posting_date, label: str) -> tuple[str, str]:
	"""Account number and kind of a payment of a report row of the year made on posting_date."""
	number, same_year, next_year = ROW_KINDS[key.split(":")[0]]
	if posting_date.year == year:
		return number, same_year
	if posting_date.year == year + 1 and next_year:
		return number, next_year
	allowed = str(year) if not next_year else _("{0} or {1}").format(year, year + 1)
	frappe.throw(
		_(
			"{0} of {1} is recorded with a payment date in {2}; for another date enter it in a Malta Tax Year"
		).format(label, year, allowed)
	)


def ledger_account(company: str, number: str) -> str:
	name = frappe.db.get_value("Account", {"company": company, "account_number": number, "is_group": 0})
	if not name:
		frappe.throw(_("Account {0} missing in company {1}").format(number, company))
	return name


def check_paid_from(paid_from: str, company: str):
	source = frappe.db.get_value(
		"Account",
		paid_from,
		["company", "is_group", "disabled", "account_type", "account_number"],
		as_dict=True,
	)
	if (
		not source
		or source.company != company
		or source.is_group
		or source.disabled
		or not (source.account_type in PAID_FROM_TYPES or source.account_number == books.DRAWINGS)
	):
		frappe.throw(
			_("Paid From must be a bank or cash account of {0}, or its account {1} Drawings").format(
				company, books.DRAWINGS
			)
		)
	return source


def match_bank_line(entry, bank_account: str, total: float) -> str | None:
	"""Reconciles the entry with the only unreconciled withdrawal of the total from the Bank Account within
	MATCH_DAYS of its date; returns the Bank Transaction, or None where there is none or more than one."""
	from erpnext.accounts.doctype.bank_reconciliation_tool.bank_reconciliation_tool import reconcile_vouchers

	day = getdate(entry.posting_date)
	lines = frappe.get_all(
		"Bank Transaction",
		filters={
			"bank_account": bank_account,
			"docstatus": 1,
			"withdrawal": total,
			"unallocated_amount": total,
			"date": ["between", [day - timedelta(days=MATCH_DAYS), day + timedelta(days=MATCH_DAYS)]],
		},
		pluck="name",
	)
	if len(lines) != 1:
		return None
	reconcile_vouchers(
		lines[0], json.dumps([{"payment_doctype": "Journal Entry", "payment_name": entry.name, "amount": total}])
	)
	return lines[0]


def list_in_saved_year(company: str, entry, lines: dict) -> str | None:
	"""Adds the payment to the saved Malta Tax Year of the payment's year, if one exists; returns its name."""
	taxpayer = taxpayer_record.for_company(company)
	year = str(getdate(entry.posting_date).year)
	name = frappe.db.get_value("Malta Tax Year", {"taxpayer": taxpayer, "basis_year": year})
	if not name:
		return None
	doc = frappe.get_doc("Malta Tax Year", name)
	doc.check_permission("write")
	persons = {
		row.company: row.person
		for row in frappe.get_doc(taxpayer_record.DOCTYPE, taxpayer).companies
	}
	for (account, kind), amount in lines.items():
		doc.append(
			"payments",
			{
				"posting_date": entry.posting_date,
				"kind": kind,
				"person": persons[entry.company],
				"amount": amount,
				"account": account,
				"voucher_type": "Journal Entry",
				"voucher_no": entry.name,
				"remarks": entry.user_remark,
			},
		)
	doc.save()
	return name
