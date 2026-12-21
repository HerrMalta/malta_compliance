"""Reads the books of a company for the place of supply (place.py) and the return of the Union scheme (oss.py): the
lines of the submitted Sales Invoices by the kind of supply and the facts of their items, with the invoices corrected
by credit notes and debit notes; the sales of the Union scheme by line with their VAT on 2230; the options and the
registrations of the Malta VAT Registration; and the rates of Malta OSS VAT Rate.

The customer's country and VAT number and the facts of the items are those at the submission of the invoice. Opening
invoices are left out, except as the original of a credit note. rows_facts finds the row of the original for each row of
a credit note or debit note. place_of_supply serves the booking scripts (docs/oss.md).
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate

from malta_compliance.setup.vat import (
	AS_INVOICED_FIELD,
	CUSTOMER_COUNTRY_FIELD,
	DISPATCHED_FIELD,
	EVIDENCE_FIELD,
	INSTALLED_FIELD,
	ITEM_FACTS,
	PLACE_COUNTRY_FIELD,
	PROOF_FIELD,
	STORED_COUNTRY_FIELD,
	STORED_FACTS,
	STORED_PROOF_FIELD,
	SUPPLY_KIND_FIELD,
	TRANSPORT_END_FIELD,
	TRIANGULAR_FIELD,
	VIRTUAL_FIELD,
)
from malta_compliance.tax.rules import NotCovered
from malta_compliance.vat import oss, oss_rules, place, registration
from malta_compliance.vat.books import DETAIL_DOCTYPE, cents, corrected_invoices
from malta_compliance.vat.categories import UNION_ACCOUNT, UNION_SCHEME
from malta_compliance.vat.oss_rules import GOODS, KINDS, MALTA, OUTSIDE_EU, SERVICES, is_member_state
from malta_compliance.vat.place import Evidence, Line, Seller

RATE_DOCTYPE = "Malta OSS VAT Rate"
EVIDENCE_DOCTYPE = "Malta Location Evidence"
# The categories of a sale to a business customer in another Member State, which pays the VAT.
BUSINESS_CATEGORIES = place.REVERSE_10 + place.REVERSE_11


def has_column(doctype: str, fieldname: str) -> bool:
	return frappe.get_meta(doctype).has_field(fieldname)


def item_facts(codes) -> dict[str, dict]:
	"""Per item its kind of supply ("kind": the field of the Item, else Goods for a stock item or a fixed-asset Item
	and Services otherwise), that field ("own_kind"), the marks of a stock item ("stock") and of a fixed-asset Item
	("fixed_asset"), and the facts of ITEM_FACTS by fieldname."""
	codes = [c for c in set(codes) if c]
	if not codes:
		return {}
	extra = [f for f in (SUPPLY_KIND_FIELD, *ITEM_FACTS) if has_column("Item", f)]
	found = {}
	for row in frappe.get_all(
		"Item", filters={"name": ["in", codes]}, fields=["name", "is_stock_item", "is_fixed_asset", *extra]
	):
		facts = {f: row.get(f) or "" for f in ITEM_FACTS}
		facts["own_kind"] = row.get(SUPPLY_KIND_FIELD) or ""
		facts["stock"] = bool(cint(row.is_stock_item))
		facts["fixed_asset"] = bool(cint(row.is_fixed_asset))
		facts["kind"] = default_kind(facts, facts["fixed_asset"])
		found[row.name] = facts
	return found


def default_kind(item: dict, fixed_asset: bool) -> str:
	"""The kind of supply of a row without its own: the field of its Item, else Goods for a stock item or a fixed
	asset, Services otherwise."""
	return item.get("own_kind") or (GOODS if item.get("stock") or fixed_asset else SERVICES)


def row_facts(row, of_item: dict) -> dict:
	"""The kind of supply, the facts of ITEM_FACTS and the mark of a fixed asset of an item row: those written by the
	submission (STORED_FACTS), empty ones included, else those entered on the row or of its Item (item_facts).
	is_fixed_asset of a stored row is the value of the Item at the last save of the invoice; a row without the field
	takes the present value."""
	item = of_item.get(row.item_code) or {}
	asset = row.get("is_fixed_asset")
	fixed_asset = bool(item.get("fixed_asset") if asset is None else cint(asset))
	stored = row.get(STORED_FACTS[SUPPLY_KIND_FIELD])
	if stored:
		facts = {"kind": stored, **{f: row.get(STORED_FACTS[f]) or "" for f in ITEM_FACTS}}
	else:
		facts = {
			"kind": row.get(SUPPLY_KIND_FIELD) or default_kind(item, fixed_asset),
			**{f: row.get(f) or item.get(f, "") for f in ITEM_FACTS},
		}
	return {**facts, "fixed_asset": fixed_asset}


def item_rows(names) -> list:
	"""The item rows of the Sales Invoices with the fields of row_facts, the row of the original invoice each corrects
	and the Item Tax Template."""
	own = [f for f in (*STORED_FACTS, *STORED_FACTS.values()) if has_column("Sales Invoice Item", f)]
	return frappe.get_all(
		"Sales Invoice Item",
		filters={"parenttype": "Sales Invoice", "parent": ["in", list(names)]},
		fields=[
			"name",
			"parent",
			"idx",
			"item_code",
			"base_net_amount",
			"is_fixed_asset",
			"sales_invoice_item",
			"item_tax_template",
			*own,
		],
		order_by="idx",
	)


def country_codes(address_names) -> dict[str, str]:
	"""ISO code of the country of each address."""
	names = [n for n in set(address_names) if n]
	if not names:
		return {}
	addresses = frappe.get_all("Address", filters={"name": ["in", names]}, fields=["name", "country"])
	codes = iso_codes([a.country for a in addresses])
	return {a.name: codes.get(a.country, "") for a in addresses}


def iso_codes(countries) -> dict[str, str]:
	"""ISO code of each Country by its name."""
	names = [n for n in set(countries) if n]
	if not names:
		return {}
	return {
		row.name: (row.code or "").upper()
		for row in frappe.get_all("Country", filters={"name": ["in", names]}, fields=["name", "code"])
	}


# Fields of the facts of a sale on a Sales Invoice, read when the column exists.
SALE_FACTS = (
	CUSTOMER_COUNTRY_FIELD,
	STORED_COUNTRY_FIELD,
	STORED_PROOF_FIELD,
	DISPATCHED_FIELD,
	TRIANGULAR_FIELD,
	PLACE_COUNTRY_FIELD,
	TRANSPORT_END_FIELD,
	INSTALLED_FIELD,
	VIRTUAL_FIELD,
	PROOF_FIELD,
	AS_INVOICED_FIELD,
)


def invoice_fields() -> list[str]:
	"""The fields of a Sales Invoice read for its place of supply."""
	fields = [
		"name",
		"posting_date",
		"customer",
		"customer_name",
		"customer_address",
		"tax_id",
		"tax_category",
		"is_return",
		"is_debit_note",
		"return_against",
		"currency",
		"base_net_total",
		"is_consolidated",
	]
	return fields + [f for f in SALE_FACTS if has_column("Sales Invoice", f)]


def invoices(company: str, first: date, last: date, extra_filters=None) -> list:
	"""The submitted Sales Invoices of the company posted from first to last, without opening invoices, with the
	facts of add_facts."""
	return read_invoices(
		company,
		{
			"is_opening": ["!=", "Yes"],
			"posting_date": ["between", [first, last]],
			**(extra_filters or {}),
		},
	)


def read_invoices(company: str, filters: dict) -> list:
	"""The submitted Sales Invoices of the company passing the filters, with the facts of add_facts."""
	return add_facts(
		frappe.get_all(
			"Sales Invoice",
			filters={"company": company, "docstatus": 1, **filters},
			fields=invoice_fields(),
			order_by="posting_date, name",
		)
	)


def add_facts(docs: list) -> list:
	"""Sets on each invoice (fields of invoice_fields) the customer's country code, whether the customer is a business
	customer with the Member State of its VAT number, the proof of business status, the invoice it corrects, the
	transport and the ISO codes of the countries of the facts.

	The country is the one entered by the user (CUSTOMER_COUNTRY_FIELD), else the one written by the submission
	(STORED_COUNTRY_FIELD), else that of the invoice address, of the customer's primary address or of the evidence of its
	location. The VAT number is the one of the invoice, which ERPNext copies from the Customer at each save until the
	submission; the present number of the Customer counts for an invoice without one only in a category of business
	customers in other Member States, or for a customer outside the EU as proof of its status."""
	customers = (
		{
			row.name: row
			for row in frappe.get_all(
				"Customer",
				filters={"name": ["in", list({d.customer for d in docs})]},
				fields=["name", "tax_id", "customer_primary_address"]
				+ ([PROOF_FIELD] if has_column("Customer", PROOF_FIELD) else []),
			)
		}
		if docs
		else {}
	)
	codes = country_codes(
		[d.customer_address for d in docs]
		+ [c.customer_primary_address for c in customers.values() if c.customer_primary_address]
	)
	country_fields = (CUSTOMER_COUNTRY_FIELD, STORED_COUNTRY_FIELD, PLACE_COUNTRY_FIELD, TRANSPORT_END_FIELD)
	places = iso_codes([d.get(f) for d in docs for f in country_fields])
	against = corrected_invoices(docs)
	for doc in docs:
		customer = customers.get(doc.customer) or frappe._dict()
		address = doc.customer_address or customer.customer_primary_address
		entered_or_stored = doc.get(CUSTOMER_COUNTRY_FIELD) or doc.get(STORED_COUNTRY_FIELD)
		doc.country = places.get(entered_or_stored) or codes.get(address, "")
		doc.against = against.get(doc.name)
		doc.dispatched = bool(cint(doc.get(DISPATCHED_FIELD)))
		doc.place_country = places.get(doc.get(PLACE_COUNTRY_FIELD), "")
		doc.transport_end = places.get(doc.get(TRANSPORT_END_FIELD), "")
		proofs = (doc.get(PROOF_FIELD), doc.get(STORED_PROOF_FIELD), customer.get(PROOF_FIELD))
		doc.proof = any(cint(proof) for proof in proofs)
	without = [doc.name for doc in docs if not doc.country]
	if without:
		items = evidence(without)
		for doc in docs:
			doc.country = doc.country or evidence_country(items.get(doc.name, []))
	for doc in docs:
		number = (doc.tax_id or "").strip()
		known = ((customers.get(doc.customer) or {}).get("tax_id") or "").strip()
		on = getdate(doc.posting_date)
		outside = doc.country not in ("", MALTA) and not is_member_state(doc.country, on)
		if not number and (outside or doc.tax_category in BUSINESS_CATEGORIES):
			number = known
		doc.business = bool(number)
		doc.vat_country = oss_rules.vat_number_state(number)
	return docs


def country_name(code: str) -> str | None:
	"""The name of the DocType Country of an ISO code; None for an empty code."""
	return frappe.db.get_value("Country", {"code": code}) if code else None


def store_countries() -> int:
	"""Writes the customer's country, as add_facts reads it, to STORED_COUNTRY_FIELD of every submitted Sales Invoice
	without a country; returns the number of invoices written."""
	names = defaultdict(list)
	empty = ["is", "not set"]
	docs = frappe.get_all(
		"Sales Invoice",
		filters={"docstatus": 1, CUSTOMER_COUNTRY_FIELD: empty, STORED_COUNTRY_FIELD: empty},
		fields=invoice_fields(),
	)
	for doc in add_facts(docs):
		if doc.country:
			names[doc.country].append(doc.name)
	for code, of_country in names.items():
		frappe.db.set_value(
			"Sales Invoice",
			{"name": ["in", of_country]},
			STORED_COUNTRY_FIELD,
			country_name(code),
			update_modified=False,
		)
	return sum(map(len, names.values()))


def evidence_country(items: list[Evidence]) -> str:
	"""The country of the evidence of an invoice without an address: of its billing address, else the one country
	all items name; empty otherwise."""
	billing = {item.country for item in items if item.kind == oss_rules.BILLING_ADDRESS and item.country}
	if len(billing) == 1:
		return billing.pop()
	named = {item.country for item in items if item.country}
	return named.pop() if len(named) == 1 else ""


def corrections(docs: list) -> tuple[dict[str, str], list]:
	"""The invoice corrected by each credit note and debit note among the Sales Invoices, continued with those corrected
	in turn by the corrected invoices, and the item rows (item_rows) of the submitted corrected invoices not among docs."""
	against, given = corrected_invoices(docs), {doc.name for doc in docs}
	read, missing = set(), set(against.values()) - given
	while missing:
		found = frappe.get_all(
			"Sales Invoice",
			filters={"name": ["in", list(missing)], "docstatus": 1},
			fields=["name", "is_return", "is_debit_note", "return_against"],
		)
		read |= {doc.name for doc in found}
		further = corrected_invoices(found)
		against.update(further)
		missing = set(further.values()) - given - read
	return against, item_rows(read) if read else []


def line_facts(found: dict) -> tuple:
	"""Line.facts of an item row from its facts as rows_facts returns them."""
	return (found["kind"], *(found[f] for f in ITEM_FACTS), found["corrects"])


def corrected_rows(row, originals: list[tuple]) -> list[tuple]:
	"""The rows of the corrected invoice (originals: each with its facts) a row of a credit note or debit note may
	correct: the row it links to (sales_invoice_item); else the rows of the same Item, when they have one set of facts;
	else, among the rows of the same Item, or among every row for an Item not in the corrected invoice, those with the
	kind and the facts entered on the row; else all of them."""
	linked = [
		entry for entry in originals if entry[0].name and entry[0].name == row.get("sales_invoice_item")
	]
	if linked:
		return linked
	same_item = [entry for entry in originals if entry[0].item_code == row.item_code]
	if same_item and len({line_facts(found) for _row, found in same_item}) == 1:
		return same_item
	entered = {"kind": row.get(SUPPLY_KIND_FIELD) or "", **{f: row.get(f) or "" for f in ITEM_FACTS}}
	given = {key: value for key, value in entered.items() if value}
	among = same_item or originals
	for wanted in (entered, given) if given else ():
		alike = [entry for entry in among if all(entry[1][key] == wanted[key] for key in wanted)]
		if alike:
			return alike
	return among


def rows_facts(items: list, against: dict[str, str], others: list = ()) -> list[dict]:
	"""The facts of each item row (row_facts). A row of an invoice correcting another one (against: the corrected
	invoice by the name of the correcting one) has the facts common to the rows it may correct (corrected_rows), and its
	own for a fact on which they differ. "corrects": Line.facts of the lines of these rows, more than one for a row not
	identified; "corrected": these rows. others: item rows of corrected invoices not among the items (corrections)."""
	every = [*items, *others]
	of_item = item_facts([row.item_code for row in every])
	of_invoice = defaultdict(list)
	for row in every:
		of_invoice[row.parent].append(row)
	known = {}

	def facts(row) -> dict:
		if id(row) in known:
			return known[id(row)]
		found = {**row_facts(row, of_item), "corrects": (), "corrected": []}
		original = against.get(row.parent)
		if original and original != row.parent and original in of_invoice:
			entries = corrected_rows(row, [(other, facts(other)) for other in of_invoice[original]])
			for key in ("kind", *ITEM_FACTS, "fixed_asset"):
				values = {of_original[key] for _row, of_original in entries}
				if len(values) == 1:
					found[key] = values.pop()
			found["corrects"] = tuple(dict.fromkeys(line_facts(of_original) for _row, of_original in entries))
			found["corrected"] = [other for other, _facts in entries]
		known[id(row)] = found
		return found

	return [facts(row) for row in items]


def lines_of(
	by_name: dict, items: list, rows: dict | None = None, corrected: tuple[dict, list] = ({}, [])
) -> list[Line]:
	"""The lines of the invoices by name (as invoices returns them) from their item rows (item_rows), grouped by the
	facts of rows_facts. corrected: the answer of corrections for corrected invoices not among them. rows, when given,
	receives the item rows per Line.key."""
	chain, others = corrected
	against = {**chain, **{name: doc.against for name, doc in by_name.items() if doc.against}}
	amounts = defaultdict(int)
	assets = {}
	for row, found in zip(items, rows_facts(items, against, others), strict=True):
		key = (row.parent, *line_facts(found))
		amounts[key] += cents(row.base_net_amount)
		assets[key] = assets.get(key, True) and found["fixed_asset"]
		if rows is not None:
			rows.setdefault(key, []).append(row)
	found_lines = []
	for (name, kind, rule, special, exemption, exemption_item, corrects), net in amounts.items():
		doc = by_name[name]
		found_lines.append(
			Line(
				name,
				getdate(doc.posting_date),
				kind,
				net,
				doc.country,
				doc.business,
				doc.dispatched,
				doc.against,
				rule=rule,
				special=special,
				exemption=exemption,
				exemption_item=exemption_item,
				place_country=doc.get("place_country") or "",
				virtual=bool(cint(doc.get(VIRTUAL_FIELD))),
				transport_end=doc.get("transport_end") or "",
				installed=bool(cint(doc.get(INSTALLED_FIELD))),
				proof=bool(doc.get("proof")),
				triangular=bool(cint(doc.get(TRIANGULAR_FIELD))),
				vat_country=doc.get("vat_country") or "",
				capital_asset=assets[(name, kind, rule, special, exemption, exemption_item, corrects)],
				corrects=corrects,
			)
		)
	return found_lines


def periods(company: str) -> tuple[list, list, object, list]:
	"""The periods of the option for services, the Union scheme registrations, the record of the company (None
	without one) and the periods of the option for goods."""
	record = registration.get(company)
	if record is None:
		return [], [], None, []
	return (
		registration.option_periods(record),
		registration.periods(record, registration.UNION_SCHEME),
		record,
		registration.option_periods(record, registration.GOODS_OPTION),
	)


def seller(company: str, year: int, names=(), rows: dict | None = None) -> tuple[Seller, dict, object]:
	"""The seller of the company with the lines of the year and the preceding year, the invoices by name and the
	Malta VAT Registration. names: invoices corrected by a sale not booked. rows: as in lines_of.

	The original of each credit note and debit note is read whatever its year, an opening invoice included. The sales
	of its own year and of the year before are read as well for an original of names, and for the original of a
	correction posted in the year when its place depends on the threshold."""
	known, complete, items = {}, set(), []

	def add(docs: list) -> None:
		new = [doc for doc in docs if doc.name not in known]
		known.update({doc.name: doc for doc in new})
		if new:
			items.extend(item_rows([doc.name for doc in new]))

	def add_years(first: int, last: int) -> None:
		docs = invoices(company, date(first, 1, 1), date(last, 12, 31))
		add(docs)
		complete.update(doc.name for doc in docs)

	add_years(year - 1, year)
	years = {year - 1, year}
	names = {name for name in names if name}
	decided = names | {
		doc.against for doc in known.values() if doc.against and getdate(doc.posting_date).year == year
	}
	searched = set()
	while True:
		missing = names | {doc.against for doc in known.values() if doc.against}
		missing -= {*known, *searched}
		if missing:
			searched |= missing
			add(read_invoices(company, {"name": ["in", list(missing)]}))
			continue
		decided |= {known[name].against for name in decided if name in known and known[name].against}
		of_line = {}
		found = lines_of(known, items, of_line)
		needed = {
			line.posting_date.year - before
			for line in found
			if line.invoice in decided and (line.invoice in names or place.counts(line, place.ALL_KINDS))
			for before in (0, 1)
		} - years
		if not needed:
			break
		years |= needed
		for each in sorted(needed):
			add_years(each, each)
	if rows is not None:
		rows.update(of_line)
	options, registrations, record, goods_options = periods(company)
	return (
		Seller(
			[line for line in found if line.invoice in complete],
			options,
			registrations,
			goods_options,
			[line for line in found if line.invoice not in complete],
		),
		known,
		record,
	)


@dataclass(frozen=True)
class Basis:
	"""What decides the tax category of a line. supply: the line, or for a line correcting an invoice the line it
	corrects; its date gives the article of the registration (10, 11 or None for neither) and the registration under
	the Union scheme. original: the invoice corrected, None for any other line; category: its tax category, which a
	line correcting it has as well, "" for an invoice without one."""

	supply: Line
	article: int | None
	registered: bool
	original: str | None = None
	category: str = ""

	def categories(self, found: place.Place | None) -> tuple[str, ...]:
		"""The fitting tax categories at the place of supply, the expected one first."""
		if self.category:
			return (self.category,)
		return place.categories_for(
			found, self.supply.kind, self.article or 10, self.registered, self.supply.posting_date
		)

	def expected(self, found: place.Place, rate: int | None = None) -> str | None:
		if self.category:
			return self.category
		return place.expected_category(
			found,
			self.supply.kind,
			self.article or 10,
			self.registered,
			self.supply.posting_date,
			rate,
			capital_asset=self.supply.capital_asset,
		)


def basis(found_seller: Seller, by_name: dict, record, line: Line) -> Basis:
	"""The basis of a line from the seller, the invoices by name and the registration as seller returns them."""
	supply = found_seller.corrected(line)
	original = found_seller.original(line)
	name, category = original.invoice if original else None, ""
	while original is not None and not category:
		category = (by_name.get(original.invoice) or {}).get("tax_category") or ""
		name = original.invoice if category else name
		original = found_seller.original(original)
	on = supply.posting_date
	return Basis(
		supply,
		article_on(record, on) if record is not None else None,
		found_seller.registered(on),
		name,
		category,
	)


def evidence(names) -> dict[str, list[Evidence]]:
	"""The evidence of the customer's location per invoice."""
	names = list(names)
	if (
		not names
		or not frappe.db.exists("DocType", EVIDENCE_DOCTYPE)
		or not has_column("Sales Invoice", EVIDENCE_FIELD)
	):
		return {}
	rows = frappe.get_all(
		EVIDENCE_DOCTYPE,
		filters={"parenttype": "Sales Invoice", "parentfield": EVIDENCE_FIELD, "parent": ["in", names]},
		fields=["parent", "evidence", "country", "provided_by"],
		order_by="idx",
	)
	codes = (
		{
			row.name: (row.code or "").upper()
			for row in frappe.get_all(
				"Country", filters={"name": ["in", list({r.country for r in rows})]}, fields=["name", "code"]
			)
		}
		if rows
		else {}
	)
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
	return frappe.db.get_value(
		"Account", {"company": company, "account_number": UNION_ACCOUNT, "is_group": 0}
	)


def allot(total: int, weights: list[int]) -> list[int]:
	"""The total in cents divided in proportion to the weights, the cents left over given to the first shares; the
	whole to the first share when the weights add up to 0."""
	whole = sum(weights)
	if not whole:
		return [total if index == 0 else 0 for index in range(len(weights))]
	shares = [int(total * weight / whole) for weight in weights]
	left = total - sum(shares)
	step = 1 if left > 0 else -1
	for index in range(abs(left)):
		shares[index % len(shares)] += step
	return shares


def union_vat(company: str, items: dict[str, list]) -> dict[str, tuple[int, tuple]]:
	"""Per item row of the invoices (item rows by invoice name) the VAT on 2230 in cents and the rates ERPNext
	applied to it, from its Item Wise Tax Detail. A difference to the VAT of the invoice goes to the row with the
	largest VAT; the VAT of an invoice without such details is divided by the net amounts."""
	account = union_account(company)
	taxes = (
		frappe.get_all(
			"Sales Taxes and Charges",
			filters={
				"parenttype": "Sales Invoice",
				"parent": ["in", list(items)],
				"account_head": account,
			},
			fields=["name", "parent", "charge_type", "base_tax_amount_after_discount_amount"],
		)
		if account
		else []
	)
	totals, computed = defaultdict(int), {}
	for tax in taxes:
		totals[tax.parent] += cents(tax.base_tax_amount_after_discount_amount)
		computed[tax.name] = tax.charge_type != "Actual"
	shares, applied, detailed = defaultdict(int), defaultdict(set), set()
	if taxes and frappe.db.exists("DocType", DETAIL_DOCTYPE):
		for detail in frappe.get_all(
			DETAIL_DOCTYPE,
			filters={"parenttype": "Sales Invoice", "tax_row": ["in", list(computed)]},
			fields=["parent", "item_row", "tax_row", "rate", "amount"],
		):
			shares[detail.item_row] += cents(detail.amount)
			detailed.add(detail.parent)
			if computed[detail.tax_row]:
				applied[detail.item_row].add(flt(detail.rate))
	for name, rows in items.items():
		if name not in detailed:
			divided = allot(totals[name], [cents(row.base_net_amount) for row in rows])
			shares.update({row.name: share for row, share in zip(rows, divided, strict=True)})
			continue
		largest = max(rows, key=lambda row: abs(shares[row.name]))
		shares[largest.name] += totals[name] - sum(shares[row.name] for row in rows)
	return {
		row.name: (shares[row.name], tuple(sorted(applied[row.name])))
		for rows in items.values()
		for row in rows
	}


def customer_state(supply: Line) -> str:
	"""The VAT code of the customer's country, MALTA or OUTSIDE_EU, "" when unknown."""
	country = supply.country
	if country not in ("", MALTA) and not is_member_state(country, supply.posting_date):
		country = OUTSIDE_EU
	return oss_rules.vat_code(country)


def supply_states(found_seller: Seller, line: Line) -> dict[str, str]:
	"""Per state where a supply of the line (Seller.supplies) takes place, by its VAT code, MALTA or OUTSIDE_EU, "". For
	a place the app does not decide the state of the customer with the reason. Several states: the row of the corrected
	invoice is not identified."""
	states = {}
	for supply in found_seller.supplies(line):
		try:
			state, reason = oss_rules.vat_code(found_seller.place(supply).where), ""
		except (NotCovered, place.MissingFact) as e:
			state, reason = customer_state(supply), str(e)
		states[state] = states.get(state) or reason
	return states


def state_names(states) -> str:
	"""The states of supply_states as text."""
	names = {MALTA: _("Malta"), OUTSIDE_EU: _("outside the EU"), "": _("not known")}
	return ", ".join(sorted(names.get(state, state) for state in states))


def unidentified(line: Line, states: dict[str, str]) -> str:
	"""The reason of a place not decided for a line correcting one of several rows in different states; "" for a line
	with one state."""
	if len(states) < 2:
		return ""
	return _("the corrected row of {0} is not identified; places of supply of the possible rows: {1}").format(
		line.against, state_names(states)
	)


def consumption_state(found_seller: Seller, line: Line) -> tuple[str, str]:
	"""The state of supply_states with its reason; for several states the state of the customer of the corrected
	invoice with the reason of unidentified."""
	states = supply_states(found_seller, line)
	reason = unidentified(line, states)
	if reason:
		return customer_state(found_seller.corrected(line)), reason
	return next(iter(states.items()))


def union_sales(company: str, first: date, last: date) -> list[oss.Sale]:
	"""The sales posted from first to last with a category of the Union scheme by line: per invoice one oss.Sale for
	each part of the return, state where its lines take place and rate applied to them, with their net amount and
	their VAT on 2230. A credit note or debit note has the place and the date of the supply it corrects; one correcting
	goods or services of one state, by rows not identified, is entered as the first of them with a note."""
	in_period = {"posting_date": ["between", [first, last]], "is_opening": ["!=", "Yes"]}
	posted = frappe.get_all(
		"Sales Invoice",
		filters={
			"company": company,
			"docstatus": 1,
			"tax_category": ["in", list(UNION_SCHEME)],
			**in_period,
		},
		fields=["name", "posting_date"],
	)
	names = {row.name for row in posted}
	found = []
	for year in sorted({getdate(row.posting_date).year for row in posted}):
		rows = {}
		found_seller, by_name, _record = seller(company, year, rows=rows)
		of_year = [line for line in found_seller.by_year(year) if line.invoice in names]
		items = defaultdict(list)
		for line in of_year:
			items[line.invoice].extend(rows[line.key])
		vat = union_vat(company, items)
		sales = {}
		for line in of_year:
			state, undecided = consumption_state(found_seller, line)
			supply = found_seller.corrected(line)
			part = oss.GOODS if supply.kind == GOODS else oss.SERVICES
			corrected = None if supply is line else supply.posting_date
			note = ""
			if not undecided and len({each.kind == GOODS for each in found_seller.supplies(line)}) > 1:
				note = _(
					"the corrected row of {0} is not identified; the possible rows are goods and services, entered "
					"under {1}"
				).format(line.against, part)
			for row in rows[line.key]:
				amount, applied = vat[row.name]
				key = (line.invoice, part, state, undecided, corrected, note, applied)
				total = sales.setdefault(key, [0, 0])
				total[0] += cents(row.base_net_amount)
				total[1] += amount
		for (name, part, state, undecided, corrected, note, _applied), (net, amount) in sales.items():
			doc = by_name[name]
			found.append(
				oss.Sale(
					"Sales Invoice",
					name,
					getdate(doc.posting_date),
					doc.customer_name or doc.customer,
					doc.tax_category,
					part,
					state,
					net,
					amount,
					doc.against if corrected else None,
					corrected,
					doc.currency or "EUR",
					undecided,
					note,
				)
			)
	return found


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
	return cents(opening), [
		(getdate(r.posting_date), cents(r.amount), r.voucher_type, r.voucher_no) for r in rows
	]


def check_company(company: str) -> None:
	"""Refuses a company not found or not readable by the user under its User Permissions."""
	if not company or not frappe.db.exists("Company", company):
		frappe.throw(_("Company {0} not found.").format(company))
	frappe.has_permission("Company", "read", company, throw=True)


def readable(doctype: str, company: str, names) -> set[str]:
	"""The documents of the company among names readable by the user, by the permission rules of a list of the
	doctype (roles, User Permissions, permission query conditions)."""
	names = list({name for name in names if name})
	if not names:
		return set()
	return set(
		frappe.get_list(
			doctype,
			filters={"company": company, "name": ["in", names]},
			pluck="name",
			limit_page_length=0,
		)
	)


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
	is the net amount in euro; kind one of oss_rules.KINDS. against: the submitted invoice of any year a credit note
	corrects, whose place, date and tax category decide the whole answer. For the booking scripts. Refuses an existing
	invoice or against not readable by the user, and one of a category of the Union scheme whose lines of the kind, or all
	lines without one of the kind, take place in different states."""
	frappe.has_permission("Sales Invoice", "read", throw=True)
	check_company(company)
	for name in (invoice, against):
		if name and frappe.db.exists("Sales Invoice", name):
			frappe.has_permission("Sales Invoice", "read", name, throw=True)
	if kind not in KINDS:
		frappe.throw(_("Kind of supply {0} is none of {1}.").format(kind, ", ".join(KINDS)))
	on = getdate(posting_date)
	found_seller, by_name, record = seller(company, on.year, [against])
	original = found_seller.of_invoice(against) if against else []
	of_kind = [line for line in original if line.kind == kind]
	booked = [
		line for line in found_seller.lines if invoice and line.invoice == invoice and line.kind == kind
	]
	candidates = booked or [
		Line(
			invoice or "(new sale)",
			on,
			kind,
			round(flt(net) * 100),
			(country or "").upper(),
			bool(cint(business)),
			bool(cint(dispatched)),
			against,
			corrects=tuple(line.facts for line in of_kind or original),
		)
	]
	candidate = candidates[0]
	states = {state for line in candidates for state in supply_states(found_seller, line)}
	name = invoice if booked else against
	if len(states) > 1 and (by_name.get(name) or {}).get("tax_category") in UNION_SCHEME:
		message = (
			_("The lines of {0} of the kind {1} take place in more than one state: {2}.")
			if booked or of_kind
			else _("{0} has no line of the kind {1}, and its lines take place in more than one state: {2}.")
		)
		frappe.throw(message.format(name, kind, state_names(states)))
	try:
		found = found_seller.place(candidate)
	except (NotCovered, place.MissingFact) as e:
		frappe.throw(str(e))
	decided_by = basis(found_seller, by_name, record, candidate)
	supply = decided_by.supply
	on = supply.posting_date
	state = found_seller.year(on.year)
	result = {
		"where": found.where,
		"source": found.source,
		"consumer_abroad": found.consumer_abroad,
		"reverse_charge": found.reverse_charge,
		"union_scheme": decided_by.registered,
		"opted": found_seller.opted(on, supply.kind),
		"article": decided_by.article if record is not None else 10,
		"categories": list(decided_by.categories(found)),
		"threshold": {
			"year": on.year,
			"amount": state.threshold.amount if state.threshold else None,
			"preceding": flt(state.preceding / 100, 2),
			"total": flt(state.total / 100, 2),
			"exceeded": found_seller.exceeded(supply) if state.threshold else False,
		},
		"review_warning": oss_rules.review_warning(on.year),
	}
	if found.consumer_abroad:
		rate = oss.rates_on(rates(), oss_rules.vat_code(found.where), on)
		result["rates"] = {"standard": rate.standard, "reduced": list(rate.reduced)} if rate else None
	return result
