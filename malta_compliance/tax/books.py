"""Figures of the books for the Maltese tax computations: the trade profit of a company in a calendar year, its
interest income, and the payments booked on the accounts 3210 Income Tax Payments and 3220 Social Security
Contributions of the app's chart. Both payment accounts are equity accounts: tax and the taxpayer's own Class 2
contributions are not expenses of the trade. A row of a Journal Entry on these accounts can name the kind of the
payment (setup/tax.py); a payment without a kind receives one by account and amount (tax/taxpayer.py, classify).
"""

import frappe
from frappe.utils import flt, getdate

# Account numbers of the chart of the app (setup/chart_self_employed.json).
DRAWINGS = "3200"
INCOME_TAX_PAYMENTS = "3210"
CLASS2_PAYMENTS = "3220"
INTEREST_INCOME = "4920"
# Field of a Journal Entry Account row holding the kind of a tax payment.
KIND_FIELD = "mc_tax_payment_kind"


def _balances(interest: bool, company: str, year: int) -> list[float]:
	comparison = "=" if interest else "!="
	rows = frappe.db.sql(
		f"""select sum(gle.credit - gle.debit) from `tabGL Entry` gle join `tabAccount` acc on acc.name = gle.account
		where gle.company = %s and gle.is_cancelled = 0 and gle.posting_date between %s and %s
		and acc.root_type in ('Income', 'Expense') and gle.voucher_type != 'Period Closing Voucher'
		and ifnull(acc.account_number, '') {comparison} %s
		group by gle.account order by gle.account""",
		(company, getdate(f"{year}-01-01"), getdate(f"{year}-12-31"), INTEREST_INCOME),
	)
	return [flt(row[0]) for row in rows]


def profit_lines(company: str, year: int) -> list[float]:
	"""Income less expenses of each income and expense account in the calendar year, the basis period of an
	individual (ITA art. 11(1)): the lines of the profit and loss account, income positive and expenses negative,
	without the interest income on account 4920 and without the entries of a Period Closing Voucher."""
	return _balances(False, company, year)


def profit(company: str, year: int) -> float:
	"""Sum of profit_lines, to the cent."""
	return flt(sum(profit_lines(company, year)), 2)


def interest_income(company: str, year: int) -> float:
	"""Interest income of the calendar year on account 4920: investment income, outside the trade profit and
	outside the earnings of SSA art. 2."""
	return flt(sum(_balances(True, company, year)), 2)


def payments(companies: list[str], first, last) -> list:
	"""Net debit per voucher, account and kind on the accounts 3210 and 3220 of the companies, posted from first to
	last, in date order. A Journal Entry whose rows name kinds gives one payment per kind; any other payment has
	the kind None."""
	if not companies:
		return []
	rows = _payments(companies, first, last)
	kinds = _journal_kinds(sorted({row.voucher_no for row in rows if row.voucher_type == "Journal Entry"}))
	result = []
	for row in rows:
		parts = kinds.get((row.voucher_no, row.account), [])
		if not any(part.kind for part in parts):
			row.kind = None
			result.append(row)
			continue
		result += [
			frappe._dict(row, amount=flt(part.amount, 2), kind=part.kind or None)
			for part in parts
			if flt(part.amount, 2) > 0
		]
	return result


def _journal_kinds(journals: list[str]) -> dict:
	"""Net debit per kind of the rows of the Journal Entries, by (entry, account)."""
	if not journals or not frappe.db.has_column("Journal Entry Account", KIND_FIELD):
		return {}
	kinds = {}
	for part in frappe.db.sql(
		f"""select parent, account, ifnull({KIND_FIELD}, '') as kind, sum(debit - credit) as amount
		from `tabJournal Entry Account` where parent in %s
		group by parent, account, ifnull({KIND_FIELD}, '')""",
		(tuple(journals),),
		as_dict=True,
	):
		kinds.setdefault((part.parent, part.account), []).append(part)
	return kinds


def _payments(companies: list[str], first, last) -> list:
	return frappe.db.sql(
		"""select gle.posting_date, gle.company, gle.account, acc.account_number, gle.voucher_type, gle.voucher_no,
			sum(gle.debit - gle.credit) as amount, max(gle.remarks) as remarks
		from `tabGL Entry` gle join `tabAccount` acc on acc.name = gle.account
		where gle.company in %s and gle.is_cancelled = 0 and gle.posting_date between %s and %s
			and acc.account_number in %s
		group by gle.posting_date, gle.company, gle.account, acc.account_number, gle.voucher_type, gle.voucher_no
		having sum(gle.debit - gle.credit) > 0
		order by gle.posting_date, gle.voucher_no""",
		(tuple(companies), first, last, (INCOME_TAX_PAYMENTS, CLASS2_PAYMENTS)),
		as_dict=True,
	)
