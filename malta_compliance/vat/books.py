"""Reads the books of a company for the VAT return of a period (return_form): the submitted invoices with their VAT
rows and their lines grouped by the rate applied to them (ERPNext's Item Wise Tax Detail), the held drafts, the
movements of the VAT accounts in the General Ledger and the settlement entries (settlement.py). Opening invoices are
left out. Settlement entries carry their period in the Journal Entry fields FROM_FIELD and TO_FIELD (setup/vat.py) and
are left out of the ledger check, as are the corrections of invoices of a registration under Article 11 or Article 12.
"""

from collections import defaultdict
from dataclasses import dataclass, field, replace
from datetime import date

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate

from malta_compliance.vat import return_form
from malta_compliance.vat.categories import (
	ACCOUNTS,
	INPUT_ACCOUNTS,
	NOT_DEDUCTIBLE,
	OUTPUT_ACCOUNTS,
	UNION_ACCOUNT,
	UNION_SCHEME,
)
from malta_compliance.vat.return_form import money

SETTLEMENT_ACCOUNT = "2290"
FROM_FIELD = "mc_vat_from_date"
TO_FIELD = "mc_vat_to_date"
# VAT accounts cleared by a settlement; 3230 holds the VAT on private acquisitions and stays.
CLEARED = INPUT_ACCOUNTS + OUTPUT_ACCOUNTS
INVOICE_DOCTYPES = ("Sales Invoice", "Purchase Invoice")
PARTY_FIELD = {"Sales Invoice": "customer_name", "Purchase Invoice": "supplier_name"}
TAX_DOCTYPE = {"Sales Invoice": "Sales Taxes and Charges", "Purchase Invoice": "Purchase Taxes and Charges"}
ITEM_DOCTYPE = {"Sales Invoice": "Sales Invoice Item", "Purchase Invoice": "Purchase Invoice Item"}
DETAIL_DOCTYPE = "Item Wise Tax Detail"


@dataclass
class ReturnData:
	"""The return of a period and the state of the books behind it. expected: debit minus credit per VAT account of
	each counted invoice; differences: vouchers whose entries on the VAT accounts differ from the counted invoices,
	with the sum of the absolute differences; movements: debit minus credit per cleared account key in the period,
	without settlement entries; documents: (doctype, name) of every document the return can name, a draft with both
	invoice doctypes."""

	company: str
	from_date: date
	to_date: date
	accounts: dict[str, str]
	result: return_form.Result
	drafts: list[str] = field(default_factory=list)
	ignored_rows: list[str] = field(default_factory=list)
	differences: list[tuple[str, str, int]] = field(default_factory=list)
	movements: dict[str, int] = field(default_factory=dict)
	settlements: list = field(default_factory=list)
	documents: set[tuple[str, str]] = field(default_factory=set)

	@property
	def label(self) -> str:
		return return_form.period_label(self.from_date, self.to_date)

	@property
	def books_payable(self) -> int:
		"""VAT payable by the movements of the cleared VAT accounts."""
		return -sum(self.movements.values())


def cents(value) -> int:
	return round(flt(value, 2) * 100)


def period(filters) -> tuple[date, date]:
	"""Period of the report filters year, period, from_date and to_date."""
	try:
		return return_form.period_dates(
			cint(filters.get("year")),
			filters.get("period"),
			getdate(filters.get("from_date")) if filters.get("from_date") else None,
			getdate(filters.get("to_date")) if filters.get("to_date") else None,
		)
	except ValueError as e:
		frappe.throw(str(e))


def vat_accounts(company: str) -> dict[str, str]:
	"""Names of the VAT accounts (keys of categories.ACCOUNTS) and of the settlement account (key "settlement")."""
	found = {}
	for key, number in {**ACCOUNTS, "settlement": SETTLEMENT_ACCOUNT}.items():
		name = frappe.db.get_value("Account", {"company": company, "account_number": number, "is_group": 0})
		if not name:
			frappe.throw(
				_(
					"Account {0} is missing in the company {1}; the VAT return needs the chart of the Malta app."
				).format(number, company)
			)
		found[key] = name
	return found


def has_settlement_fields() -> bool:
	meta = frappe.get_meta("Journal Entry")
	return bool(meta.has_field(FROM_FIELD) and meta.has_field(TO_FIELD))


def vat_return(
	company: str,
	from_date: date,
	to_date: date,
	adjustment_vat_department: int = 0,
	adjustment_registered_person: int = 0,
	credit_bf: int = 0,
) -> ReturnData:
	accounts = vat_accounts(company)
	key_of = {name: key for key, name in accounts.items() if key != "settlement"}
	union = frappe.db.get_value("Account", {"company": company, "account_number": UNION_ACCOUNT, "is_group": 0})
	invoices, expected, ignored = [], {}, []
	drafts = []
	for doctype in INVOICE_DOCTYPES:
		dated = {"company": company, "posting_date": ["between", [from_date, to_date]]}
		drafts += frappe.get_all(doctype, filters={**dated, "docstatus": 0}, pluck="name", order_by="name")
		docs = frappe.get_all(
			doctype,
			filters={**dated, "docstatus": 1, "is_opening": ["!=", "Yes"]},
			fields=[
				"name",
				"posting_date",
				PARTY_FIELD[doctype],
				"tax_category",
				"base_net_total",
				"is_return",
				"return_against",
				*(["is_debit_note"] if doctype == "Sales Invoice" else []),
			],
			order_by="posting_date, name",
		)
		corrected = corrected_categories(doctype, docs)
		taxes, lines, details = defaultdict(list), defaultdict(list), defaultdict(list)
		if docs:
			names = [d.name for d in docs]
			fields = [
				"name",
				"parent",
				"account_head",
				"charge_type",
				"rate",
				"base_tax_amount_after_discount_amount",
			]
			if doctype == "Purchase Invoice":
				fields.append("add_deduct_tax")
			for row in frappe.get_all(
				TAX_DOCTYPE[doctype],
				filters={"parenttype": doctype, "parent": ["in", [d.name for d in docs]]},
				fields=fields,
				order_by="idx",
			):
				taxes[row.parent].append(row)
			for line in frappe.get_all(
				ITEM_DOCTYPE[doctype],
				filters={"parent": ["in", names]},
				fields=["name", "parent", "base_net_amount"],
				order_by="idx",
			):
				lines[line.parent].append(line)
			if frappe.db.exists("DocType", DETAIL_DOCTYPE):
				for detail in frappe.get_all(
					DETAIL_DOCTYPE,
					filters={"parenttype": doctype, "parent": ["in", names]},
					fields=["parent", "item_row", "tax_row", "rate", "amount"],
				):
					details[detail.parent].append(detail)
		for doc in docs:
			invoice, posted, rows_ignored = read_invoice(
				doctype, doc, taxes[doc.name], key_of, union, lines[doc.name], details[doc.name]
			)
			invoice = replace(invoice, corrected=corrected.get(doc.name, ""))
			invoices.append(invoice)
			expected[(doctype, doc.name)] = posted
			ignored += rows_ignored
	result = return_form.compute(invoices, adjustment_vat_department, adjustment_registered_person, credit_bf)
	counted = {(i.doctype, i.name) for i in result.counted}
	apart = {(i.doctype, i.name) for i in result.other_registration}
	moved = {
		voucher: by_account
		for voucher, by_account in ledger(company, from_date, to_date, accounts).items()
		if voucher not in apart
	}
	data = ReturnData(company, from_date, to_date, accounts, result, drafts, ignored)
	data.differences = differences(moved, {k: v for k, v in expected.items() if k in counted})
	cleared = {accounts[key]: key for key in CLEARED}
	movements = defaultdict(int)
	for by_account in moved.values():
		for account, amount in by_account.items():
			if account in cleared:
				movements[cleared[account]] += amount
	data.movements = {key: movements[key] for key in CLEARED}
	data.settlements = settlements(company, accounts, from_date, to_date)
	data.documents = {
		*expected,
		*((doctype, name) for doctype in INVOICE_DOCTYPES for name in drafts),
		*((doctype, name) for doctype, name, _difference in data.differences),
		*(("Journal Entry", entry.name) for entry in data.settlements),
	}
	return data


def corrected_invoices(docs: list) -> dict[str, str]:
	"""The name of the invoice each credit note and debit note among the invoices corrects."""
	return {
		doc.name: doc.return_against
		for doc in docs
		if doc.return_against and (cint(doc.is_return) or cint(doc.get("is_debit_note")))
	}


def corrected_categories(doctype: str, docs: list) -> dict[str, str]:
	"""The tax category of the invoice each credit note and debit note among the invoices corrects."""
	against = corrected_invoices(docs)
	if not against:
		return {}
	categories = dict(
		frappe.get_all(
			doctype,
			filters={"name": ["in", list(set(against.values()))], "docstatus": 1},
			fields=["name", "tax_category"],
			as_list=True,
		)
	)
	return {name: categories.get(original) or "" for name, original in against.items()}


def read_invoice(
	doctype: str, doc, rows, key_of: dict[str, str], union: str | None = None, lines=(), details=()
):
	"""The invoice for return_form, the entries its VAT rows post (debit minus credit per account) and the rows the
	return does not count. In a category whose self-charged VAT is not deductible, the Add row on an account other
	than a VAT account (5960 Non-recoverable VAT, or the fixed asset account of an asset) is that VAT as a cost of
	the purchase. On a sale of the Union scheme, the rows on its account `union` (2230) hold the VAT of another
	Member State, which the return of the Union scheme reads (oss.py). lines and details: the invoice's item rows
	and their Item Wise Tax Detail rows, from which its parts by rate are read (parts)."""
	sale = doctype == "Sales Invoice"
	cost_rows = not sale and doc.tax_category in NOT_DEDUCTIBLE
	union_rows = sale and union and doc.tax_category in UNION_SCHEME
	output = input_vat = 0
	rates, posted, ignored = [], defaultdict(int), []
	for row in rows:
		amount = cents(row.base_tax_amount_after_discount_amount)
		if union_rows and row.account_head == union:
			continue
		key = key_of.get(row.account_head)
		deduct = not sale and row.add_deduct_tax == "Deduct"
		if key is None:
			if amount and not (cost_rows and not deduct):
				ignored.append(f"{doc.name}: {row.account_head} {money(amount)}")
			continue
		if row.charge_type != "Actual":
			rates.append(flt(row.rate))
		if key in OUTPUT_ACCOUNTS and (sale or deduct):
			output += amount
		elif key in INPUT_ACCOUNTS and not sale and not deduct:
			input_vat += amount
		elif not (key == "private_vat" and not sale and not deduct):
			if amount:
				ignored.append(f"{doc.name}: {row.account_head} {money(amount)}")
			continue
		posted[row.account_head] += -amount if (sale or deduct) else amount
	invoice = return_form.Invoice(
		doctype=doctype,
		name=doc.name,
		posting_date=doc.posting_date,
		party=doc.get(PARTY_FIELD[doctype]) or "",
		category=doc.tax_category or "",
		base=cents(doc.base_net_total),
		output_vat=output,
		input_vat=input_vat,
		rates=tuple(rates),
		parts=parts(doctype, rows, lines, details, key_of),
	)
	return invoice, dict(posted), ignored


def parts(doctype: str, rows, lines, details, key_of: dict[str, str]) -> tuple[return_form.Part, ...]:
	"""The lines of an invoice grouped by the rate ERPNext applied to their VAT rows computed on the net total (the
	rate of the row, or of the line's Item Tax Template), each with its tax base and its share of the VAT of every VAT
	row. Empty for an invoice without such rows; an invoice whose VAT rows all hold an amount has no rate per line."""
	sale = doctype == "Sales Invoice"
	vat_rows = {row.name: row for row in rows if key_of.get(row.account_head)}
	if not lines or not any(row.charge_type != "Actual" for row in vat_rows.values()):
		return ()
	rates, output, input_vat = defaultdict(set), defaultdict(int), defaultdict(int)
	for detail in details:
		row = vat_rows.get(detail.tax_row)
		if row is None:
			continue
		if row.charge_type != "Actual":
			rates[detail.item_row].add(flt(detail.rate))
		# ERPNext stores the share of a Deduct row with the opposite sign of the row.
		deduct = not sale and row.add_deduct_tax == "Deduct"
		amount = -cents(detail.amount) if deduct else cents(detail.amount)
		key = key_of[row.account_head]
		if key in OUTPUT_ACCOUNTS and (sale or deduct):
			output[detail.item_row] += amount
		elif key in INPUT_ACCOUNTS and not sale and not deduct:
			input_vat[detail.item_row] += amount
	groups = {}
	for line in lines:
		group = groups.setdefault(return_form.one_rate(rates[line.name]), [0, 0, 0])
		group[0] += cents(line.base_net_amount)
		group[1] += output[line.name]
		group[2] += input_vat[line.name]
	return tuple(return_form.Part(rate, *amounts) for rate, amounts in groups.items())


def settlement_entries(company: str, from_date: date, to_date: date) -> list[str]:
	"""Submitted settlement entries posted in the period."""
	if not has_settlement_fields():
		return []
	return frappe.get_all(
		"Journal Entry",
		filters=[
			["company", "=", company],
			["docstatus", "=", 1],
			[FROM_FIELD, "is", "set"],
			["posting_date", "between", [from_date, to_date]],
		],
		pluck="name",
	)


def ledger(company: str, from_date: date, to_date: date, accounts: dict[str, str]):
	"""Debit minus credit per voucher and VAT account in the period, without settlement entries."""
	exclude = set(settlement_entries(company, from_date, to_date))
	vat_names = [name for key, name in accounts.items() if key != "settlement"]
	moved = defaultdict(lambda: defaultdict(int))
	for row in frappe.get_all(
		"GL Entry",
		filters={
			"company": company,
			"is_cancelled": 0,
			"posting_date": ["between", [from_date, to_date]],
			"account": ["in", vat_names],
		},
		fields=["voucher_type", "voucher_no", "account", "debit", "credit"],
	):
		if row.voucher_type == "Journal Entry" and row.voucher_no in exclude:
			continue
		moved[(row.voucher_type, row.voucher_no)][row.account] += cents(row.debit) - cents(row.credit)
	return moved


def differences(moved, expected) -> list[tuple[str, str, int]]:
	found = []
	for voucher in sorted(set(moved) | set(expected), key=lambda v: (v[0], v[1])):
		posted, wanted = moved.get(voucher, {}), expected.get(voucher, {})
		difference = sum(abs(posted.get(a, 0) - wanted.get(a, 0)) for a in set(posted) | set(wanted))
		if difference:
			found.append((voucher[0], voucher[1], difference))
	return found


def settlements(company: str, accounts: dict[str, str], from_date: date, to_date: date) -> list:
	"""Settlement entries, draft or submitted, whose period overlaps the given one, with the VAT payable they
	clear (cleared) and the amount they book on the settlement account (filed), both in cents."""
	if not has_settlement_fields():
		return []
	entries = frappe.get_all(
		"Journal Entry",
		filters=[
			["company", "=", company],
			["docstatus", "<", 2],
			[FROM_FIELD, "<=", to_date],
			[TO_FIELD, ">=", from_date],
		],
		fields=["name", "docstatus", "posting_date", FROM_FIELD, TO_FIELD],
		order_by=f"{FROM_FIELD}, name",
	)
	if not entries:
		return []
	cleared_names = {accounts[key] for key in CLEARED}
	rows = defaultdict(list)
	for row in frappe.get_all(
		"Journal Entry Account",
		filters={"parenttype": "Journal Entry", "parent": ["in", [e.name for e in entries]]},
		fields=["parent", "account", "debit", "credit"],
	):
		rows[row.parent].append(row)
	for entry in entries:
		entry.from_date = getdate(entry.get(FROM_FIELD))
		entry.to_date = getdate(entry.get(TO_FIELD))
		entry.cleared = sum(
			cents(r.debit) - cents(r.credit) for r in rows[entry.name] if r.account in cleared_names
		)
		entry.filed = sum(
			cents(r.credit) - cents(r.debit) for r in rows[entry.name] if r.account == accounts["settlement"]
		)
	return entries
