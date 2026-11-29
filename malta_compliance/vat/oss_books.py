"""Reads the books of a company for the place of supply (place.py) and the return of the Union scheme (oss.py): the
lines of the submitted Sales Invoices by the kind of supply of their items, the customer's country (of the invoice
address, the customer's primary address, or else the evidence of the customer's location) and VAT number,
the dispatch of goods and the evidence of the customer's location; the sales of the Union scheme with their VAT on
2230; the option and the registrations of the Malta VAT Registration; and the rates of Malta OSS VAT Rate. Opening
invoices are left out. place_of_supply serves the booking scripts (docs/oss.md).
"""

from collections import defaultdict
from datetime import date

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate

from malta_compliance.vat import oss, oss_rules, place, registration
from malta_compliance.vat.books import cents
from malta_compliance.vat.categories import UNION_ACCOUNT, UNION_SCHEME
from malta_compliance.vat.oss_rules import GOODS, KINDS, SERVICES, TBE
from malta_compliance.vat.place import Evidence, Line, Seller
from malta_compliance.setup.vat import DISPATCHED_FIELD, EVIDENCE_FIELD, SUPPLY_KIND_FIELD

RATE_DOCTYPE = "Malta OSS VAT Rate"
EVIDENCE_DOCTYPE = "Malta Location Evidence"


def has_column(doctype: str, fieldname: str) -> bool:
	return frappe.get_meta(doctype).has_field(fieldname)


def item_kinds(codes) -> dict[str, str]:
	"""The kind of supply of each item: its field, or Goods for a stock item and Services otherwise."""
	codes = [c for c in set(codes) if c]
	if not codes:
		return {}
	fields = ["name", "is_stock_item"] + ([SUPPLY_KIND_FIELD] if has_column("Item", SUPPLY_KIND_FIELD) else [])
	return {
		row.name: row.get(SUPPLY_KIND_FIELD) or (GOODS if row.is_stock_item else SERVICES)
		for row in frappe.get_all("Item", filters={"name": ["in", codes]}, fields=fields)
	}


def country_codes(address_names) -> dict[str, str]:
	"""ISO code of the country of each address."""
	names = [n for n in set(address_names) if n]
	if not names:
		return {}
	addresses = frappe.get_all("Address", filters={"name": ["in", names]}, fields=["name", "country"])
	codes = {
		row.name: (row.code or "").upper()
		for row in frappe.get_all(
			"Country", filters={"name": ["in", [a.country for a in addresses if a.country]]}, fields=["name", "code"]
		)
	}
	return {a.name: codes.get(a.country, "") for a in addresses}


def invoices(company: str, first: date, last: date, extra_filters=None) -> list:
	"""The submitted Sales Invoices of the company posted from first to last, without opening invoices, with the
	customer's country code (from the invoice address, else the customer's primary address) and VAT number."""
	fields = [
		"name",
		"posting_date",
		"customer",
		"customer_name",
		"customer_address",
		"tax_id",
		"tax_category",
		"is_return",
		"return_against",
		"currency",
		"base_net_total",
	]
	if has_column("Sales Invoice", DISPATCHED_FIELD):
		fields.append(DISPATCHED_FIELD)
	docs = frappe.get_all(
		"Sales Invoice",
		filters={
			"company": company,
			"docstatus": 1,
			"is_opening": ["!=", "Yes"],
			"posting_date": ["between", [first, last]],
			**(extra_filters or {}),
		},
		fields=fields,
		order_by="posting_date, name",
	)
	customers = {
		row.name: row
		for row in frappe.get_all(
			"Customer",
			filters={"name": ["in", list({d.customer for d in docs})]},
			fields=["name", "tax_id", "customer_primary_address"],
		)
	} if docs else {}
	codes = country_codes(
		[d.customer_address for d in docs]
		+ [c.customer_primary_address for c in customers.values() if c.customer_primary_address]
	)
	for doc in docs:
		customer = customers.get(doc.customer) or frappe._dict()
		address = doc.customer_address or customer.customer_primary_address
		doc.country = codes.get(address, "") if address else ""
		doc.business = bool((doc.tax_id or customer.tax_id or "").strip())
		doc.dispatched = bool(cint(doc.get(DISPATCHED_FIELD)))
	without = [doc.name for doc in docs if not doc.country]
	if without:
		items = evidence(without)
		for doc in docs:
			doc.country = doc.country or evidence_country(items.get(doc.name, []))
	return docs


def evidence_country(items: list[Evidence]) -> str:
	"""The country of the evidence of an invoice without an address: of its billing address, else the one country
	all items name; empty otherwise."""
	billing = {item.country for item in items if item.kind == oss_rules.BILLING_ADDRESS and item.country}
	if len(billing) == 1:
		return billing.pop()
	named = {item.country for item in items if item.country}
	return named.pop() if len(named) == 1 else ""


def lines(company: str, first: date, last: date) -> tuple[list[Line], dict]:
	"""The lines of the invoices posted from first to last whose items are of the kinds the rules decide, one per
	invoice and kind, and the invoices by name."""
	docs = invoices(company, first, last)
	by_name = {doc.name: doc for doc in docs}
	if not docs:
		return [], by_name
	fields = ["parent", "item_code", "base_net_amount"]
	if has_column("Sales Invoice Item", SUPPLY_KIND_FIELD):
		fields.append(SUPPLY_KIND_FIELD)
	items = frappe.get_all(
		"Sales Invoice Item",
		filters={"parenttype": "Sales Invoice", "parent": ["in", list(by_name)]},
		fields=fields,
		order_by="idx",
	)
	kinds = item_kinds([row.item_code for row in items])
	of_line = {}
	for row in items:
		of_line[id(row)] = row.get(SUPPLY_KIND_FIELD) or kinds.get(row.item_code, SERVICES)
	decided = defaultdict(set)
	for row in items:
		if of_line[id(row)] in (TBE, GOODS):
			decided[row.parent].add(of_line[id(row)])
	amounts = defaultdict(int)
	for row in items:
		kind = of_line[id(row)]
		doc = by_name[row.parent]
		# A credit note line without its own kind corrects the supply of its invoice, when that is of one kind.
		original = decided.get(doc.return_against) if doc.is_return and not row.get(SUPPLY_KIND_FIELD) else None
		if original and len(original) == 1:
			kind = next(iter(original))
		if kind in (TBE, GOODS):
			amounts[(row.parent, kind)] += cents(row.base_net_amount)
	found = []
	for (name, kind), net in amounts.items():
		doc = by_name[name]
		found.append(
			Line(
				name,
				getdate(doc.posting_date),
				kind,
				net,
				doc.country,
				doc.business,
				doc.dispatched,
				doc.return_against if doc.is_return else None,
			)
		)
	return found, by_name


def periods(company: str) -> tuple[list, list, object]:
	"""The option periods, the Union scheme registrations and the record of the company (None without one)."""
	record = registration.get(company)
	if record is None:
		return [], [], None
	return registration.option_periods(record), registration.periods(record, registration.UNION_SCHEME), record


def seller(company: str, year: int) -> tuple[Seller, dict, object]:
	"""The seller of the company with the lines of the year and the preceding year, the invoices by name and the
	Malta VAT Registration."""
	found, by_name = lines(company, date(year - 1, 1, 1), date(year, 12, 31))
	options, registrations, record = periods(company)
	return Seller(found, options, registrations), by_name, record


def evidence(names) -> dict[str, list[Evidence]]:
	"""The evidence of the customer's location per invoice."""
	names = list(names)
	if not names or not frappe.db.exists("DocType", EVIDENCE_DOCTYPE) or not has_column(
		"Sales Invoice", EVIDENCE_FIELD
	):
		return {}
	rows = frappe.get_all(
		EVIDENCE_DOCTYPE,
		filters={"parenttype": "Sales Invoice", "parentfield": EVIDENCE_FIELD, "parent": ["in", names]},
		fields=["parent", "evidence", "country", "provided_by"],
		order_by="idx",
	)
	codes = {
		row.name: (row.code or "").upper()
		for row in frappe.get_all(
			"Country", filters={"name": ["in", list({r.country for r in rows})]}, fields=["name", "code"]
		)
	} if rows else {}
	found = defaultdict(list)
	for row in rows:
		found[row.parent].append(Evidence(row.evidence, codes.get(row.country, ""), row.provided_by))
	return found


def rates() -> list[oss.Rate]:
	from malta_compliance.malta_compliance.doctype.malta_oss_vat_rate.malta_oss_vat_rate import reduced

	return [
		oss.Rate(
			row.member_state,
			getdate(row.valid_from),
			getdate(row.valid_to) if row.valid_to else None,
			flt(row.standard_rate),
			tuple(reduced(row.reduced_rates)),
		)
		for row in frappe.get_all(
			RATE_DOCTYPE,
			fields=["member_state", "valid_from", "valid_to", "standard_rate", "reduced_rates"],
			order_by="member_state, valid_from",
		)
	]


def union_account(company: str) -> str | None:
	return frappe.db.get_value("Account", {"company": company, "account_number": UNION_ACCOUNT, "is_group": 0})


def union_sales(company: str, first: date, last: date) -> list[oss.Sale]:
	"""The sales posted from first to last with a category of the Union scheme, with the VAT on 2230."""
	docs = invoices(company, first, last, {"tax_category": ["in", list(UNION_SCHEME)]})
	if not docs:
		return []
	account = union_account(company)
	vat = defaultdict(int)
	if account:
		for row in frappe.get_all(
			"Sales Taxes and Charges",
			filters={
				"parenttype": "Sales Invoice",
				"parent": ["in", [d.name for d in docs]],
				"account_head": account,
			},
			fields=["parent", "base_tax_amount_after_discount_amount"],
		):
			vat[row.parent] += cents(row.base_tax_amount_after_discount_amount)
	originals = {
		row.name: getdate(row.posting_date)
		for row in frappe.get_all(
			"Sales Invoice",
			filters={"name": ["in", [d.return_against for d in docs if d.return_against]]},
			fields=["name", "posting_date"],
		)
	} if any(d.return_against for d in docs) else {}
	return [
		oss.Sale(
			"Sales Invoice",
			doc.name,
			getdate(doc.posting_date),
			doc.customer_name or doc.customer,
			doc.tax_category,
			UNION_SCHEME[doc.tax_category],
			oss_rules.vat_code(doc.country) if doc.country else "",
			cents(doc.base_net_total),
			vat[doc.name],
			doc.return_against if doc.is_return else None,
			originals.get(doc.return_against) if doc.is_return else None,
			doc.currency or "EUR",
		)
		for doc in docs
	]


def union_drafts(company: str, first: date, last: date) -> list[str]:
	return frappe.get_all(
		"Sales Invoice",
		filters={
			"company": company,
			"docstatus": 0,
			"posting_date": ["between", [first, last]],
			"tax_category": ["in", list(UNION_SCHEME)],
		},
		pluck="name",
		order_by="name",
	)


def union_movements(company: str, first: date, last: date) -> tuple[int, list]:
	"""The balance of 2230 at the end of `first - 1` and the vouchers other than Sales Invoices that moved it from
	first to last: (date, debit minus credit, voucher type, voucher)."""
	account = union_account(company)
	if not account:
		return 0, []
	opening = frappe.db.sql(
		"""select coalesce(sum(debit - credit), 0) from `tabGL Entry`
		where company = %s and account = %s and is_cancelled = 0 and posting_date < %s""",
		(company, account, first),
	)[0][0]
	rows = frappe.db.sql(
		"""select posting_date, voucher_type, voucher_no, sum(debit - credit) as amount
		from `tabGL Entry`
		where company = %s and account = %s and is_cancelled = 0 and voucher_type != 'Sales Invoice'
			and posting_date between %s and %s
		group by posting_date, voucher_type, voucher_no
		having sum(debit - credit) != 0
		order by posting_date, voucher_no""",
		(company, account, first, last),
		as_dict=True,
	)
	return cents(opening), [(getdate(r.posting_date), cents(r.amount), r.voucher_type, r.voucher_no) for r in rows]


def article_on(record, on: date) -> int | None:
	"""10 or 11 for the registration of the company on the date; 10 without a record."""
	if record is None:
		return 10
	found = registration.article_on(record, on)
	return {registration.ARTICLE_10: 10, registration.ARTICLE_11: 11}.get(found)


@frappe.whitelist()
def place_of_supply(
	company: str,
	posting_date: str,
	kind: str,
	country: str,
	business=0,
	net=0,
	dispatched=0,
	against: str | None = None,
	invoice: str | None = None,
) -> dict:
	"""The place of supply of a sale of the company not yet booked (or of the booked invoice `invoice`), from the
	booked sales of its year and the preceding year: where it takes place, the source, whether it is a supply to
	a consumer in another Member State or a reverse charge, the registration under the Union scheme on its date,
	the fitting tax categories, the rates of that state and the threshold of the year. country is an ISO code; net
	is the net amount in euro; kind one of oss_rules.KINDS. For the booking scripts."""
	frappe.has_permission("Sales Invoice", "read", throw=True)
	if kind not in KINDS:
		frappe.throw(_("Kind of supply {0} is none of {1}.").format(kind, ", ".join(KINDS)))
	on = getdate(posting_date)
	found_seller, _invoices, record = seller(company, on.year)
	candidate = next(
		(line for line in found_seller.lines if invoice and line.invoice == invoice and line.kind == kind), None
	) or Line(
		invoice or "(new sale)",
		on,
		kind,
		round(flt(net) * 100),
		(country or "").upper(),
		bool(cint(business)),
		bool(cint(dispatched)),
		against,
	)
	try:
		found = found_seller.place(candidate)
	except (place.NotCovered, place.UnknownCountry) as e:
		frappe.throw(str(e))
	article = article_on(record, on)
	registered = found_seller.registered(on)
	state = found_seller.year(on.year)
	result = {
		"where": found.where if found else None,
		"source": found.source if found else None,
		"consumer_abroad": bool(found and found.consumer_abroad),
		"reverse_charge": bool(found and found.reverse_charge),
		"union_scheme": registered,
		"opted": found_seller.opted(on),
		"article": article,
		"categories": list(place.categories_for(found, kind, article or 10, registered)),
		"threshold": {
			"year": on.year,
			"amount": state.threshold.amount if state.threshold else None,
			"preceding": flt(state.preceding / 100, 2),
			"total": flt(state.total / 100, 2),
			"exceeded": found_seller.exceeded(candidate) if state.threshold else False,
		},
		"review_warning": oss_rules.review_warning(on.year),
	}
	if found and found.consumer_abroad:
		rate = oss.rates_on(rates(), oss_rules.vat_code(found.where), on)
		result["rates"] = {"standard": rate.standard, "reduced": list(rate.reduced)} if rate else None
	return result
