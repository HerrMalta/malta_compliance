"""Reads the books of a company for the Article 11 declaration (declaration.py) and the notices of Article 12
(article12.py): the submitted Sales and Purchase Invoices of a period without opening invoices, the held drafts, and
the payments of self-charged VAT. The VAT self-charged on a purchase is the total of its tax rows deducted on 2220
Output VAT Reverse Charge; a debit on that account from any other voucher is a payment.

A sale of the Union scheme counts at its net total, without the VAT of the Member State of consumption. The lines of
a sale marked as the sale of a fixed asset are left out of the turnover; the other lines of an invoice of a capital
asset count by their own place of supply (docs/vat-articles-11-12.md).
"""

from collections import defaultdict
from datetime import date

import frappe
from frappe import _
from frappe.utils import getdate

from malta_compliance.tax.rules import NotCovered
from malta_compliance.vat import oss_books, place
from malta_compliance.vat.books import INVOICE_DOCTYPES, PARTY_FIELD, cents
from malta_compliance.vat.categories import (
	ACCOUNTS,
	ARTICLE_11_BY_TITLE,
	CAPITAL_ASSET_SALES,
	TURNOVER_MALTA,
	TURNOVER_OUTSIDE,
	UNION_SCHEME,
)
from malta_compliance.vat.declaration import Document

PAYABLE = ACCOUNTS["output_reverse"]


def payable_account(company: str) -> str:
	"""Name of the account holding the self-charged VAT payable."""
	name = frappe.db.get_value("Account", {"company": company, "account_number": PAYABLE, "is_group": 0})
	if not name:
		frappe.throw(
			_("Account {0} is missing in the company {1}; the report needs the chart of the Malta app.").format(
				PAYABLE, company
			)
		)
	return name


def drafts(company: str, first: date, last: date) -> list[str]:
	"""Names of the draft invoices dated from first to last."""
	names = []
	for doctype in INVOICE_DOCTYPES:
		names += frappe.get_all(
			doctype,
			filters={"company": company, "posting_date": ["between", [first, last]], "docstatus": 0},
			pluck="name",
			order_by="name",
		)
	return names


def fixed_assets(company: str, docs: list) -> tuple[dict[str, int], dict[str, tuple[int, int]]]:
	"""Per Sales Invoice with a line of a fixed asset the net amount of these lines in cents, and per such invoice
	with a category of CAPITAL_ASSET_SALES the net amounts of its other lines taking place in Malta and outside it. A
	row of a credit note or debit note has the mark of the row it corrects, and one of an invoice of a capital asset
	counts as its original does."""
	if not docs:
		return {}, {}
	against, corrected = oss_books.corrections(docs)
	rows = [*oss_books.item_rows({doc.name for doc in docs}), *corrected]
	facts = oss_books.rows_facts(rows, against)
	marks = {row.name: found["fixed_asset"] for row, found in zip(rows, facts, strict=True)}
	assets, with_asset = defaultdict(int), {row.parent for row in rows if marks[row.name]}
	for row in rows:
		if marks[row.name]:
			assets[row.parent] += cents(row.base_net_amount)
	mixed = {
		doc.name: getdate(doc.posting_date).year
		for doc in docs
		if doc.tax_category in CAPITAL_ASSET_SALES
		and {doc.name, against.get(doc.name)} & with_asset
		and any(row.parent == doc.name and not marks[row.name] for row in rows)
	}
	beside = {}
	for year in sorted(set(mixed.values())):
		of_line = {}
		seller, _invoices, _record = oss_books.seller(company, year, rows=of_line)
		for line in seller.by_year(year):
			if line.invoice not in mixed:
				continue
			net = sum(cents(row.base_net_amount) for row in of_line[line.key] if not marks[row.name])
			malta, outside = beside.get(line.invoice, (0, 0))
			if turnover_kind(seller, line) == TURNOVER_OUTSIDE:
				beside[line.invoice] = (malta, outside + net)
			else:
				beside[line.invoice] = (malta + net, outside)
	return assets, beside


def turnover_kind(seller: place.Seller, line: place.Line) -> str:
	"""The turnover kind of the Article 11 category expected for a line that is no capital asset; TURNOVER_MALTA for
	a place the app does not decide."""
	supply = seller.corrected(line)
	try:
		found = seller.place(line)
	except NotCovered, place.MissingFact:
		return TURNOVER_MALTA
	expected = place.expected_category(
		found, supply.kind, 11, seller.registered(supply.posting_date), supply.posting_date
	)
	return ARTICLE_11_BY_TITLE[expected].turnover


def documents(company: str, first: date, last: date) -> list[Document]:
	"""The submitted invoices posted from first to last, in date order."""
	payable = payable_account(company)
	found = []
	for doctype in INVOICE_DOCTYPES:
		dated = {"company": company, "posting_date": ["between", [first, last]]}
		fields = ["name", "posting_date", PARTY_FIELD[doctype], "tax_category", "base_grand_total", "base_net_total"]
		purchase = doctype == "Purchase Invoice"
		if purchase:
			fields.append("bill_date")
		else:
			fields += ["is_return", "is_debit_note", "return_against"]
		docs = frappe.get_all(
			doctype,
			filters={**dated, "docstatus": 1, "is_opening": ["!=", "Yes"]},
			fields=fields,
			order_by="posting_date, name",
		)
		charged = defaultdict(int)
		if purchase and docs:
			for row in frappe.get_all(
				"Purchase Taxes and Charges",
				filters={
					"parenttype": doctype,
					"parent": ["in", [d.name for d in docs]],
					"account_head": payable,
					"add_deduct_tax": "Deduct",
				},
				fields=["parent", "base_tax_amount_after_discount_amount"],
			):
				charged[row.parent] += cents(row.base_tax_amount_after_discount_amount)
		assets, beside = fixed_assets(company, docs) if not purchase else ({}, {})
		for doc in docs:
			vat = charged[doc.name]
			total = doc.base_net_total if doc.tax_category in UNION_SCHEME else doc.base_grand_total
			found.append(
				Document(
					doctype=doctype,
					name=doc.name,
					posting_date=getdate(doc.posting_date),
					party=doc.get(PARTY_FIELD[doctype]) or "",
					category=doc.tax_category or "",
					amount=cents(total) + vat,
					net=cents(doc.base_net_total) if purchase else cents(total),
					vat=vat,
					invoice_date=getdate(doc.bill_date) if purchase and doc.bill_date else None,
					capital_assets=assets.get(doc.name, 0),
					beside_malta=beside.get(doc.name, (0, 0))[0],
					beside_outside=beside.get(doc.name, (0, 0))[1],
				)
			)
	found.sort(key=lambda d: (d.posting_date, d.doctype, d.name))
	return found


def payments(company: str, first: date, last: date) -> list[tuple[date, int, str, str]]:
	"""Payments of self-charged VAT posted from first to last: date, amount in cents, voucher type and voucher of
	every voucher other than a Purchase Invoice with a net debit on the payable account."""
	rows = frappe.db.sql(
		"""select posting_date, voucher_type, voucher_no, sum(debit - credit) as amount
		from `tabGL Entry`
		where company = %s and account = %s and is_cancelled = 0 and voucher_type != 'Purchase Invoice'
			and posting_date between %s and %s
		group by posting_date, voucher_type, voucher_no
		having sum(debit - credit) > 0
		order by posting_date, voucher_no""",
		(company, payable_account(company), first, last),
		as_dict=True,
	)
	return [(getdate(row.posting_date), cents(row.amount), row.voucher_type, row.voucher_no) for row in rows]
