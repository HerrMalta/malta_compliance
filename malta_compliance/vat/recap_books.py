"""Reads the books of a company for the recapitulative statement (recap.py, docs/recapitulative-statement.md): the
submitted Sales Invoices of the listed tax categories, or marked as triangular trade, with the customer's VAT number
and the goods and services of their items by the kind of supply; the submitted records "Malta Recapitulative Entry"
(transfers of own goods and call-off stock); the drafts of the period; and the registrations of the company.
download returns the upload file of the MTCA portal.
"""

from collections import defaultdict
from datetime import date

import frappe
from frappe import _
from frappe.utils import cint, getdate

from malta_compliance import rights
from malta_compliance.vat import recap, recap_rules, registration
from malta_compliance.vat.books import cents
from malta_compliance.vat.oss_books import corrections, has_column, item_rows, rows_facts
from malta_compliance.vat.oss_rules import GOODS
from malta_compliance.setup.vat import TRIANGULAR_FIELD

ENTRY_DOCTYPE = "Malta Recapitulative Entry"
TRANSFER = "Transfer of own goods"
CALL_OFF = "Call-off stock"
ENTRY_FIELDS = ["name", "posting_date", "entry_type", "vat_number", "party_name", "goods_value", "replaced_vat_number"]
FORMATS = {"pipe": ("txt", "text/plain"), "xml": ("xml", "application/xml")}


def all_categories(first: date, last: date) -> list[str]:
	"""The categories listed by any rule in force between the dates."""
	found = set()
	for version in recap_rules.STATEMENT_RULES:
		if version.first <= last and (version.last is None or first <= version.last):
			found.update(version.categories)
	return sorted(found)


def invoice_filters(company: str, first: date, last: date, docstatus: int) -> tuple[dict, list]:
	filters = {
		"company": company,
		"docstatus": docstatus,
		"is_opening": ["!=", "Yes"],
		"posting_date": ["between", [first, last]],
	}
	or_filters = [["tax_category", "in", all_categories(first, last)]]
	if has_column("Sales Invoice", TRIANGULAR_FIELD):
		or_filters.append([TRIANGULAR_FIELD, "=", 1])
	return filters, or_filters


def invoice_supplies(company: str, first: date, last: date) -> list[recap.Supply]:
	"""The submitted Sales Invoices posted from first to last of a listed category or marked as triangular trade,
	without opening invoices, split into goods and services by the kind of supply of their items. A credit note or
	debit note has the kind of supply and the customer's VAT number of the invoice it corrects."""
	filters, or_filters = invoice_filters(company, first, last, 1)
	fields = [
		"name",
		"posting_date",
		"customer",
		"customer_name",
		"tax_id",
		"tax_category",
		"is_return",
		"is_debit_note",
		"return_against",
	]
	if has_column("Sales Invoice", TRIANGULAR_FIELD):
		fields.append(TRIANGULAR_FIELD)
	docs = frappe.get_all(
		"Sales Invoice", filters=filters, or_filters=or_filters, fields=fields, order_by="posting_date, name"
	)
	if not docs:
		return []
	numbers = dict(
		frappe.get_all(
			"Customer",
			filters={"name": ["in", list({d.customer for d in docs})]},
			fields=["name", "tax_id"],
			as_list=True,
		)
	)
	against, corrected = corrections(docs)
	numbers_of_original = (
		dict(
			frappe.get_all(
				"Sales Invoice",
				filters={"name": ["in", list(against.values())]},
				fields=["name", "tax_id"],
				as_list=True,
			)
		)
		if against
		else {}
	)
	items = item_rows({doc.name for doc in docs})
	goods, services = defaultdict(int), defaultdict(int)
	for row, found in zip(items, rows_facts(items, against, corrected), strict=True):
		if found["kind"] == GOODS:
			goods[row.parent] += cents(row.base_net_amount)
		else:
			services[row.parent] += cents(row.base_net_amount)
	return [
		recap.Supply(
			"Sales Invoice",
			doc.name,
			getdate(doc.posting_date),
			recap_rules.normalize(
				numbers_of_original.get(against.get(doc.name)) or doc.tax_id or numbers.get(doc.customer)
			),
			doc.customer_name or doc.customer,
			goods[doc.name],
			services[doc.name],
			doc.tax_category,
			bool(cint(doc.get(TRIANGULAR_FIELD))),
		)
		for doc in docs
	]


def entries(company: str, first: date, last: date, docstatus: int = 1) -> list:
	if not frappe.db.exists("DocType", ENTRY_DOCTYPE):
		return []
	return frappe.get_all(
		ENTRY_DOCTYPE,
		filters={"company": company, "docstatus": docstatus, "posting_date": ["between", [first, last]]},
		fields=ENTRY_FIELDS,
		order_by="posting_date, name",
	)


def entry_supplies(company: str, first: date, last: date) -> tuple[list[recap.Supply], list[recap.CallOff]]:
	"""The transfers of own goods and the call-off stock of the submitted records."""
	transfers, call_offs = [], []
	for row in entries(company, first, last):
		on = getdate(row.posting_date)
		number = recap_rules.normalize(row.vat_number)
		name = row.party_name or company
		if row.entry_type == CALL_OFF:
			call_offs.append(recap.CallOff(row.name, on, number, name, recap_rules.normalize(row.replaced_vat_number)))
		else:
			transfers.append(recap.Supply(ENTRY_DOCTYPE, row.name, on, number, name, cents(row.goods_value), 0))
	return transfers, call_offs


def window_start(first: date, quarterly: bool) -> date:
	"""First day read for a period: for a quarter the first day of the fourth quarter before it (threshold)."""
	return date(first.year - 1, first.month, 1) if quarterly else first


def statement(company: str, year: int, period: str) -> recap.Statement:
	first, last, quarterly = recap_rules.period_bounds(year, period)
	start = window_start(first, quarterly)
	transfers, call_offs = entry_supplies(company, start, last)
	return recap.compute(invoice_supplies(company, start, last) + transfers, call_offs, first, last, quarterly)


def drafts(company: str, first: date, last: date) -> list[str]:
	"""Draft Sales Invoices of a listed category or triangular trade, and draft records, dated in the period."""
	filters, or_filters = invoice_filters(company, first, last, 0)
	names = frappe.get_all("Sales Invoice", filters=filters, or_filters=or_filters, pluck="name", order_by="name")
	return names + [row.name for row in entries(company, first, last, docstatus=0)]


def registrations(company: str, first: date, last: date) -> tuple[list[str], object]:
	"""The registrations of the company under Articles 10, 11 and 12 in the period, and its record (None without
	one)."""
	record = registration.get(company)
	if record is None:
		return [], None
	return [
		article
		for article in (registration.ARTICLE_10, registration.ARTICLE_11, registration.ARTICLE_12)
		if registration.overlaps(record, article, first, last)
	], record


def own_vat_number(company: str) -> str:
	return recap_rules.normalize(frappe.get_cached_value("Company", company, "tax_id"))


def check_permission(company: str) -> None:
	frappe.has_permission("Sales Invoice", "read", throw=True)
	rights.check_company(company)


@frappe.whitelist(methods=["GET"])
def download(company: str, year: int | str, period: str, file_format: str = "pipe") -> None:
	"""The upload file of the statement, pipe-delimited or XML, with the lines the portal accepts."""
	check_permission(company)
	if file_format not in FORMATS:
		frappe.throw(_("Format {0} is none of {1}.").format(file_format, ", ".join(FORMATS)))
	year = cint(year)
	if period not in recap_rules.PERIODS:
		frappe.throw(_("Period {0} is none of {1}.").format(period, ", ".join(recap_rules.PERIODS)))
	result = statement(company, year, period)
	if not result.file_lines:
		label = recap_rules.period_label(year, period)
		frappe.throw(_("The statement of {0} has no line to declare.").format(label))
	extension, content_type = FORMATS[file_format]
	content = recap.pipe_file(result) if file_format == "pipe" else recap.xml_file(result)
	frappe.response["filename"] = f"recapitulative-statement-{year}-{period.lower()}.{extension}"
	frappe.response["filecontent"] = content.encode("utf-8")
	frappe.response["content_type"] = content_type
	frappe.response["type"] = "download"
