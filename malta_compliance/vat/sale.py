"""Tax treatment of a sale of a company by place.py on the books of oss_books.py (docs/place-of-supply.md). treatment
returns for a sale not yet booked the place of supply of each line and the Sales Invoices to write; check_submission
stops the submission of a Sales Invoice whose tax category does not fit the place of supply of a line or the invoice
it corrects; store_customer_facts and store_item_facts write the facts at the submission to fields of their own, which
a draft never reads.

A net amount computed from an amount including VAT equals the net amount of the line on a Sales Invoice written from
the answer, as ERPNext computes it (determine_exclusive_rate of erpnext/controllers/taxes_and_totals.py): rounded by
the rounding method of the System Settings, the rounding carried from line to line among the lines of one invoice with
the same item taxes unless Accounts Settings rounds the tax per row.
"""

import math
from dataclasses import dataclass
from datetime import date
from functools import cache

import frappe
from frappe import _
from frappe.contacts.doctype.address.address import get_default_address
from frappe.model.meta import get_field_precision
from frappe.utils import cint, flt, getdate

from malta_compliance import rights
from malta_compliance.setup.vat import (
	AS_INVOICED_FIELD,
	CUSTOMER_COUNTRY_FIELD,
	EXEMPTION_FIELD,
	ITEM_FACTS,
	ITEM_TAX_TITLE,
	PROOF_FIELD,
	STORED_COUNTRY_FIELD,
	STORED_FACTS,
	STORED_PROOF_FIELD,
	SUPPLY_KIND_FIELD,
)
from malta_compliance.tax.rules import NotCovered
from malta_compliance.vat import oss, oss_books, oss_rules, place, registration
from malta_compliance.vat.books import cents
from malta_compliance.vat.categories import ITEM_TAX_RATES, UNION_SCHEME
from malta_compliance.vat.oss_rules import GOODS, KINDS, MALTA, OUTSIDE_EU, TBE, is_member_state
from malta_compliance.vat.place import Line, MissingFact, Seller

NEW_SALE = "(new sale)"
# Income accounts by their numbers in setup/chart_self_employed.json.
EU_BUSINESS_ACCOUNT = "4100"
OUTSIDE_ACCOUNT = "4200"
MALTA_ACCOUNT = "4300"
# Maltese rate of a line without an Item Tax Template of the app (VAT Act art. 19(1)).
STANDARD_RATE = 18
# Facts of the sale accepted by treatment, with the Line attribute each sets.
SALE_FACTS = {
	"dispatched": "dispatched",
	"place_country": "place_country",
	"transport_end": "transport_end",
	"installed": "installed",
	"virtual": "virtual",
	"triangular": "triangular",
}
COUNTRY_FACTS = ("place_country", "transport_end")
# Names accepted in a customer given as a dict and in a line of the input of treatment.
CUSTOMER_NAMES = ("name", "country", "business", "tax_id", "proof")
LINE_NAMES = ("item_code", "amount", "kind", "rate", *(f.removeprefix("mc_") for f in ITEM_FACTS))
# Values accepted for the facts of a line, by the key of the line in the input of treatment.
CHOICES = {
	"service_rule": oss_rules.SERVICE_RULES,
	"special_goods": oss_rules.SPECIAL_GOODS,
	"exemption": oss_rules.EXEMPTIONS,
}
# Field named in "missing" when the place of a line changes with the VAT included in its amount.
NET_AMOUNT = "net amount"
# Passes of the computation of net amounts from amounts including VAT before the cycle of places is reported.
MAX_PASSES = 10
# Field named in "missing" for a line taxable in Malta with the rate 0 from its Item and no exemption.
EXEMPTION = "exemption"
EXEMPTION_SOURCE = "VAT Act, art. 9(1)(a) and 19; Fifth Schedule"
# Field named in "missing" for a line of the Union scheme without a recorded rate of its Member State.
UNION_RATE = "union scheme rate"


@dataclass
class Given:
	"""A line of the sale as given and checked: kind, the facts of ITEM_FACTS by field, the Maltese rate in percent,
	the amount in the currency of the company, and the mark of a fixed-asset Item."""

	index: int
	item_code: str
	kind: str
	own: dict
	rate: int
	amount: float
	fixed_asset: bool = False


def to_code(country: str | None, argument: str) -> str:
	"""The ISO code of a country given by its code or by its name in the DocType Country, both case-insensitive; ""
	for no value. Refuses a value naming no Country with a code, naming the argument and the value."""
	value = (country or "").strip()
	if not value:
		return ""
	row = None
	if len(value) == 2:
		row = frappe.db.get_value("Country", {"code": value}, ["name", "code"], as_dict=True)
	row = row or frappe.db.get_value("Country", value, ["name", "code"], as_dict=True)
	if not row or not row.code:
		frappe.throw(
			_("{0} {1} names no Country, neither by its code nor by its name.").format(argument, value)
		)
	return row.code.upper()


def refuse_unknown(given: dict, accepted, label: str) -> None:
	"""Refuses a dict of the input holding a name outside the accepted ones, naming the unknown names."""
	unknown = [str(name) for name in given if name not in accepted]
	if unknown:
		frappe.throw(
			_("{0}: {1} is none of the names {2}.").format(label, ", ".join(unknown), ", ".join(accepted))
		)


def customer_address(customer: str) -> str | None:
	"""The primary address of a customer, else the default address, which ERPNext enters on its Sales Invoice."""
	primary = frappe.db.get_value("Customer", customer, "customer_primary_address")
	return primary or get_default_address("Customer", customer)


def customer_facts(customer) -> frappe._dict:
	"""country (ISO code), business and proof of a stored Customer given by name, which the user may read, or of a
	dict with country (code or name), business, tax_id and proof."""
	customer = (
		frappe.parse_json(customer) if isinstance(customer, str) and customer.startswith("{") else customer
	)
	if isinstance(customer, dict):
		refuse_unknown(customer, CUSTOMER_NAMES, "customer")
		tax_id = (customer.get("tax_id") or "").strip()
		return frappe._dict(
			name=customer.get("name") or "",
			country=to_code(customer.get("country"), "customer country"),
			business=bool(cint(customer.get("business")) or tax_id),
			proof=bool(cint(customer.get("proof"))),
			vat_country=oss_rules.vat_number_state(tax_id),
		)
	if not customer or not frappe.db.exists("Customer", customer):
		frappe.throw(_("Customer {0} not found.").format(customer))
	frappe.has_permission("Customer", "read", customer, throw=True)
	row = frappe.db.get_value("Customer", customer, ["tax_id"], as_dict=True)
	address = customer_address(customer)
	proof = oss_books.has_column("Customer", PROOF_FIELD) and cint(
		frappe.db.get_value("Customer", customer, PROOF_FIELD)
	)
	return frappe._dict(
		name=customer,
		country=oss_books.country_codes([address]).get(address, "") if address else "",
		business=bool((row.tax_id or "").strip()),
		proof=bool(proof),
		vat_country=oss_rules.vat_number_state(row.tax_id),
	)


def item_rates(company: str, codes, on: date) -> dict[str, int]:
	"""The Maltese rate of each item by the Item Tax Template of the app ("Malta VAT <rate>%") on its Item or Item
	Group valid on the date; STANDARD_RATE without one."""
	abbr = frappe.get_cached_value("Company", company, "abbr")
	templates = {f"{ITEM_TAX_TITLE.format(rate=rate)} - {abbr}": rate for rate in ITEM_TAX_RATES}

	def from_rows(parenttype: str, parent: str) -> int | None:
		for row in frappe.get_all(
			"Item Tax",
			filters={"parenttype": parenttype, "parent": parent},
			fields=["item_tax_template", "valid_from"],
			order_by="valid_from desc",
		):
			if row.item_tax_template in templates and (not row.valid_from or getdate(row.valid_from) <= on):
				return templates[row.item_tax_template]
		return None

	rates = {}
	for code in {c for c in codes if c}:
		rate = from_rows("Item", code)
		group = frappe.db.get_value("Item", code, "item_group")
		while rate is None and group:
			rate = from_rows("Item Group", group)
			group = frappe.db.get_value("Item Group", group, "parent_item_group")
		rates[code] = STANDARD_RATE if rate is None else rate
	return rates


def item_tax_template(company: str, rate: int) -> str | None:
	abbr = frappe.get_cached_value("Company", company, "abbr")
	name = f"{ITEM_TAX_TITLE.format(rate=rate)} - {abbr}"
	return name if frappe.db.exists("Item Tax Template", name) else None


def income_number(category: str, line: Line) -> str:
	"""The number of the income account of a line by its category, as the booking scripts choose it: a business
	customer in another Member State 4100, a supply outside Malta 4200, a supply in Malta 4300; goods under Article
	11 by the customer's place."""
	if category in place.REVERSE_10 or category in place.REVERSE_11:
		return EU_BUSINESS_ACCOUNT
	outside = (*place.OUTSIDE_10, *place.OUTSIDE_11, *place.GOODS_OUTSIDE_11)
	if category in outside or category in UNION_SCHEME:
		return OUTSIDE_ACCOUNT
	if category in place.GOODS_MALTA_11:
		if line.business and is_member_state(line.country, line.posting_date):
			return EU_BUSINESS_ACCOUNT
		if line.country not in ("", MALTA) and not is_member_state(line.country, line.posting_date):
			return OUTSIDE_ACCOUNT
	return MALTA_ACCOUNT


def account_of(company: str, number: str) -> str | None:
	return frappe.db.get_value("Account", {"company": company, "account_number": number, "is_group": 0})


def place_dict(found: place.Place | None) -> dict | None:
	if found is None:
		return None
	return {
		"where": found.where,
		"source": found.source,
		"consumer_abroad": found.consumer_abroad,
		"reverse_charge": found.reverse_charge,
		"exemption": found.exemption or None,
		"exemption_source": found.exemption_source or None,
		"intra_community": found.intra_community,
		"business_abroad": found.business_abroad,
	}


def decide(seller: Seller, line: Line) -> tuple[place.Place | None, str, dict | None]:
	"""The place of a line, or None with the reason and, for a missing fact, its field and provision."""
	try:
		return seller.place(line), "", None
	except MissingFact as e:
		return None, str(e), {"field": e.field, "provision": e.provision}
	except NotCovered as e:
		return None, str(e), None


def template_rows(
	company: str, category: str, union_rate: float | None, included: bool
) -> tuple[str | None, list]:
	"""The Sales Taxes and Charges Template of the company for the category with its rows ready to copy; the rows of
	the Union scheme at union_rate. (None, []) for a category without a template."""
	abbr = frappe.get_cached_value("Company", company, "abbr")
	name = f"{category} - {abbr}"
	if not frappe.db.exists("Sales Taxes and Charges Template", name):
		return None, []
	rows = []
	for row in frappe.get_doc("Sales Taxes and Charges Template", name).taxes:
		rate = flt(union_rate) if category in UNION_SCHEME and union_rate is not None else flt(row.rate)
		rows.append(
			{
				"charge_type": row.charge_type,
				"account_head": row.account_head,
				"description": row.description,
				"rate": rate,
				"cost_center": row.cost_center,
				"included_in_print_rate": 1 if included and rate else 0,
			}
		)
	return name, rows


def number(value) -> float | None:
	"""The value as a finite number; None for an empty or non-numeric value."""
	if value is None or isinstance(value, bool) or (isinstance(value, str) and not value.strip()):
		return None
	try:
		found = float(value)
	except TypeError, ValueError:
		return None
	return found if math.isfinite(found) else None


def check_lines(rows: list, of_item: dict, rates: dict) -> list[Given]:
	"""The lines of the input, each with a stored item, a kind of KINDS, facts of CHOICES, a given rate of
	place.MALTA_BY_RATE and an amount of at least 0; refuses any other line and a name outside LINE_NAMES."""
	checked = []
	for index, row in enumerate(rows):
		label = index + 1
		refuse_unknown(row, LINE_NAMES, _("Line {0}").format(label))
		code = row.get("item_code")
		if not code or not frappe.db.exists("Item", code):
			frappe.throw(_("Line {0}: item {1} not found.").format(label, code or ""))
		item = of_item.get(code) or {"kind": oss_rules.SERVICES}
		kind = row.get("kind") or item["kind"]
		if kind not in KINDS:
			frappe.throw(
				_("Line {0}: kind of supply {1} is none of {2}.").format(label, kind, ", ".join(KINDS))
			)
		own = {f: row.get(f.removeprefix("mc_"), item.get(f, "")) or "" for f in ITEM_FACTS}
		for key, allowed in CHOICES.items():
			value = own[f"mc_{key}"]
			if value not in ("", *allowed):
				frappe.throw(
					_("Line {0}: {1} {2} is none of {3}.").format(label, key, value, ", ".join(allowed))
				)
		rate = rates.get(code, STANDARD_RATE)
		if row.get("rate") not in (None, ""):
			given = number(row.get("rate"))
			if given is None or given not in place.MALTA_BY_RATE:
				frappe.throw(
					_(
						"Line {0}: rate {1} is none of the rates of a supply taxable in Malta, {2}. A line without "
						"VAT in Malta names its exemption in exemption and exemption_item."
					).format(
						label,
						row.get("rate"),
						", ".join(str(r) for r in sorted(place.MALTA_BY_RATE, reverse=True)),
					)
				)
			rate = int(given)
		amount = number(row.get("amount"))
		if row.get("amount") in (None, ""):
			frappe.throw(_("Line {0}: the amount is missing.").format(label))
		if amount is None:
			frappe.throw(_("Line {0}: the amount {1} is no number.").format(label, row.get("amount")))
		if amount < 0:
			frappe.throw(
				_(
					"Line {0}: the amount is negative. A credit note takes the place of supply of the invoice it "
					"corrects, which the method place_of_supply decides with that invoice."
				).format(label)
			)
		checked.append(Given(index, code, kind, own, rate, amount, bool(item.get("fixed_asset"))))
	return checked


def net_precision(company: str) -> int:
	"""Decimals of the net amount of a Sales Invoice line in the currency of the company."""
	field = frappe.get_meta("Sales Invoice Item").get_field("net_amount")
	return get_field_precision(
		field, currency=frappe.get_cached_value("Company", company, "default_currency")
	)


def template_rates(name: str | None, cache: dict) -> dict:
	"""Percent per account of an Item Tax Template, None for an account marked not applicable."""
	if not name:
		return {}
	if name not in cache:
		cache[name] = {
			row.tax_type: None if cint(row.get("not_applicable")) else flt(row.tax_rate)
			for row in frappe.get_doc("Item Tax Template", name).taxes
		}
	return cache[name]


def included_percent(taxes: list[dict], rates: dict) -> float:
	"""The percent of VAT included in the amount of a line on an invoice with the tax rows: each row included in the
	print rate on the net total, at the rate of the line's Item Tax Template for its account."""
	percent = 0.0
	for row in taxes:
		if not row["included_in_print_rate"] or row["charge_type"] != "On Net Total":
			continue
		rate = rates[row["account_head"]] if row["account_head"] in rates else row["rate"]
		percent += flt(rate) if rate is not None else 0
	return percent


def net_cents(given: list[Given], slots: dict, precision: int, carry: bool) -> dict[int, int]:
	"""Cents of the net amount of each line given with VAT included. slots: per line index (invoice number or None,
	percent included, key of its item taxes); lines of one invoice with one key carry the rounding."""
	totals = {}
	nets = {}
	for entry in given:
		invoice, percent, taxes_key = slots[entry.index]
		amount = flt(entry.amount, precision)
		if not percent:
			nets[entry.index] = cents(amount)
			continue
		unrounded = amount / (1 + percent / 100.0)
		net = flt(unrounded, precision)
		if carry and invoice is not None:
			total = totals.setdefault((invoice, taxes_key), [0.0, 0.0])
			total[0] += unrounded
			net = flt(flt(total[0], precision) - total[1], precision)
			total[1] += net
		nets[entry.index] = cents(net)
	return nets


@frappe.whitelist()
def treatment(company: str, posting_date: str, customer, lines, facts=None, amounts_include_vat=0) -> dict:
	"""The tax treatment of a sale of the company not yet booked, from the booked sales of its year and the preceding
	year. customer: the name of a Customer or a dict with country (ISO code or name), business, tax_id and proof.
	facts: the facts of the sale (SALE_FACTS; countries as ISO code or name). lines: dicts with item_code and amount
	(at least 0), optionally kind, the Maltese rate and the facts of ITEM_FACTS without the prefix mc_
	(service_rule, special_goods, exemption, exemption_item), which replace those of the Item. amounts_include_vat:
	the amounts include the VAT of the line. A missing fact is listed in "missing", as is a line of the Union scheme
	without a recorded rate of its Member State; a case the app does not decide in "not_covered". Refuses a company,
	customer or item not found or not readable by the user, an unknown name, and a value outside its list."""
	frappe.has_permission("Sales Invoice", "read", throw=True)
	rights.check_company(company)
	on = getdate(posting_date)
	buyer = customer_facts(customer)
	facts = frappe._dict(frappe.parse_json(facts) if isinstance(facts, str) else (facts or {}))
	refuse_unknown(facts, tuple(SALE_FACTS), "facts")
	rows = [
		frappe._dict(row) for row in (frappe.parse_json(lines) if isinstance(lines, str) else lines or [])
	]
	if not rows:
		frappe.throw(_("The sale has no lines."))
	gross = bool(cint(amounts_include_vat))
	booked, _invoices, record = oss_books.seller(company, on.year)
	article = oss_books.article_on(record, on) if record else None
	applied = article or 10
	codes = [row.get("item_code") for row in rows]
	given = check_lines(rows, oss_books.item_facts(codes), item_rates(company, codes, on))
	precision = net_precision(company)
	carry = not cint(frappe.db.get_single_value("Accounts Settings", "round_row_wise_tax"))
	rates_cache = {}
	sale = {name: facts.get(name) for name in SALE_FACTS}
	for name in COUNTRY_FACTS:
		sale[name] = to_code(sale[name], name)
		if sale[name] == MALTA and name == "place_country":
			sale[name] = ""

	def decided(nets: dict[int, int]) -> tuple[dict, Seller, dict]:
		amounts, keys = {}, {}
		for entry in given:
			key = (entry.kind, *entry.own.values())
			amounts[key] = amounts.get(key, 0) + nets[entry.index]
			keys[entry.index] = key
		candidates = {
			key: Line(
				NEW_SALE,
				on,
				key[0],
				net,
				buyer.country,
				buyer.business,
				bool(cint(sale["dispatched"])),
				rule=key[1],
				special=key[2],
				exemption=key[3],
				exemption_item=key[4],
				place_country=sale["place_country"],
				virtual=bool(cint(sale["virtual"])),
				transport_end=sale["transport_end"],
				installed=bool(cint(sale["installed"])),
				proof=buyer.proof,
				triangular=bool(cint(sale["triangular"])),
				vat_country=buyer.vat_country,
			)
			for key, net in amounts.items()
		}
		seller = Seller(
			[*booked.lines, *candidates.values()],
			booked.options,
			booked.registrations,
			booked.goods_options,
			booked.originals,
		)
		of_line = {index: candidates[key] for index, key in keys.items()}
		return of_line, seller, {entry.index: decide(seller, of_line[entry.index]) for entry in given}

	recorded = cache(oss_books.rates)

	def union_rates(where: str) -> oss.Rate | None:
		return oss.rates_on(recorded(), oss_rules.vat_code(where), on)

	def layout(seller: Seller, decisions: dict) -> tuple[dict, list]:
		"""Per decided line its category, invoice and Item Tax Template; the invoices with their tax rows, one per
		category and, for the Union scheme, per Member State of consumption. A line taxable in Malta under Article 10
		at a rate outside place.MALTA_BY_RATE, and a line of the Union scheme without a recorded rate of its Member
		State, gets none."""
		registered = seller.registered(on)
		per_line, groups = {}, {}
		for entry in given:
			found = decisions[entry.index][0]
			if found is None:
				continue
			category = place.expected_category(
				found, entry.kind, applied, registered, on, entry.rate, capital_asset=entry.fixed_asset
			)
			taxable_malta = applied == 10 and category in place.MALTA_10
			if taxable_malta and entry.rate not in place.MALTA_BY_RATE:
				continue
			if category in UNION_SCHEME and union_rates(found.where) is None:
				continue
			if taxable_malta:
				key = "malta"
			elif category in UNION_SCHEME:
				key = (category, found.where)
			else:
				key = category
			groups.setdefault(key, {"tax_category": category, "lines": [], "where": found.where})
			groups[key]["lines"].append(entry.index)
			per_line[entry.index] = {
				"tax_category": category,
				"categories": list(place.categories_for(found, entry.kind, applied, registered, on)),
				"taxable_malta": taxable_malta,
				"item_tax_template": item_tax_template(company, entry.rate) if taxable_malta else None,
				"invoice": list(groups).index(key),
			}
		invoices = []
		for group in groups.values():
			union_rate = state_rates = None
			if group["tax_category"] in UNION_SCHEME:
				known = union_rates(group["where"])
				union_rate = known.standard
				state_rates = {"standard": known.standard, "reduced": list(known.reduced)}
			template, taxes = template_rows(company, group["tax_category"], union_rate, gross)
			invoices.append(
				{
					"tax_category": group["tax_category"],
					"taxes_and_charges": template,
					"taxes": taxes,
					"lines": group["lines"],
					"rates": state_rates,
				}
			)
		return per_line, invoices

	def unplaced_percent(entry: Given) -> float:
		"""The VAT included in a line without an invoice: its Maltese rate under Article 10, unless exempt."""
		return entry.rate if applied == 10 and not entry.own["mc_exemption"] else 0

	def slots(per_line: dict, invoices: list) -> dict:
		found = {}
		for entry in given:
			placed = per_line.get(entry.index)
			if placed is None:
				found[entry.index] = (None, unplaced_percent(entry), None)
				continue
			rates = template_rates(placed["item_tax_template"], rates_cache)
			taxes = invoices[placed["invoice"]]["taxes"]
			key = tuple(sorted(rates.items(), key=lambda pair: pair[0]))
			found[entry.index] = (placed["invoice"], included_percent(taxes, rates), key)
		return found

	unsettled = {}
	if gross:
		nets = net_cents(given, {e.index: (None, unplaced_percent(e), None) for e in given}, precision, carry)
		history = []
		while True:
			of_line, seller, decisions = decided(nets)
			following = net_cents(given, slots(*layout(seller, decisions)), precision, carry)
			if following == nets:
				break
			history.append((nets, decisions))
			earlier = [state for state, _d in history]
			if following in earlier or len(history) >= MAX_PASSES:
				cycle = history[earlier.index(following) :] if following in earlier else history
				unsettled = unsettled_lines(cycle)
				break
			nets = following
		for index in unsettled:
			decisions[index] = (None, "", None)
	else:
		nets = {entry.index: cents(flt(entry.amount, precision)) for entry in given}
		of_line, seller, decisions = decided(nets)
	per_line, invoices = layout(seller, decisions)
	registered = seller.registered(on)
	result_lines, missing, not_covered = [], [], []
	for entry in given:
		line = of_line[entry.index]
		found, reason, fact = decisions[entry.index]
		placed = per_line.get(entry.index)
		result = {
			"index": entry.index,
			"item_code": entry.item_code,
			"kind": entry.kind,
			**{f.removeprefix("mc_"): entry.own[f] or None for f in ITEM_FACTS},
			"net": flt(nets[entry.index] / 100, 2),
			"place": place_dict(found),
			"tax_category": placed["tax_category"] if placed else None,
			"categories": placed["categories"] if placed else [],
			"rate": entry.rate if placed and placed["taxable_malta"] else None,
			"item_tax_template": placed["item_tax_template"] if placed else None,
			"income_account": account_of(company, income_number(placed["tax_category"], line))
			if placed
			else None,
			"invoice": placed["invoice"] if placed else None,
		}
		if entry.index in unsettled:
			missing.append({"line": entry.index, **unsettled[entry.index]})
		elif found is None and fact:
			missing.append({"line": entry.index, **fact, "message": reason})
		elif found is None:
			not_covered.append({"line": entry.index, "message": reason})
		elif placed is None and found.consumer_abroad:
			missing.append({"line": entry.index, "field": UNION_RATE, **missing_rate(found.where, on)})
		elif placed is None:
			missing.append(
				{
					"line": entry.index,
					"field": EXEMPTION,
					"provision": EXEMPTION_SOURCE,
					"message": _(
						"The rate {0} of the Item is none of the rates of a supply taxable in Malta; name the "
						"exemption of the Fifth Schedule in exemption and exemption_item."
					).format(entry.rate),
				}
			)
		result_lines.append(result)
	state = booked.year(on.year)
	counted = [of_line[entry.index] for entry in given if of_line[entry.index].kind in (TBE, GOODS)]
	return {
		"company": company,
		"posting_date": on.isoformat(),
		"customer": {"country": buyer.country, "business": buyer.business, "proof": buyer.proof},
		"registration": {
			"article": {10: registration.ARTICLE_10, 11: registration.ARTICLE_11}.get(article),
			"union_scheme": registered,
			"services_option": seller.opted(on, TBE),
			"goods_option": seller.opted(on, GOODS),
			"note": None
			if article
			else _(
				"The company has no registration under Article 10 or Article 11 on {0}; the answer follows "
				"Article 10."
			).format(on.isoformat()),
		},
		"lines": result_lines,
		"invoices": invoices,
		"threshold": {
			"year": on.year,
			"amount": state.threshold.amount if state.threshold else None,
			"preceding": flt(state.preceding / 100, 2),
			"total": flt(state.total / 100, 2),
			"exceeded": any(seller.exceeded(line) for line in counted) if state.threshold else False,
		},
		"missing": missing,
		"not_covered": not_covered,
		"review_warning": oss_rules.review_warning(on.year),
	}


def unsettled_lines(cycle: list) -> dict[int, dict]:
	"""Per line whose place changes between the passes of a cycle of net amounts the entry of "missing": the net
	amounts and the places of the passes."""
	found = {}
	for index in cycle[0][1]:
		outcomes = [(nets[index], decisions[index][0]) for nets, decisions in cycle]
		places = {(o.where, o.source) if o else None for _net, o in outcomes}
		if len(places) < 2:
			continue
		described = "; ".join(
			_("net {0}: {1}").format(flt(net / 100, 2), where_text(o) if o else _("not decided"))
			for net, o in outcomes
		)
		found[index] = {
			"field": NET_AMOUNT,
			"provision": next((o.source for _net, o in outcomes if o), ""),
			"message": _(
				"{0}: the place of supply depends on the VAT included in the amount ({1}); give the net amount."
			).format(NEW_SALE, described),
		}
	return found


def missing_rate(where: str, on: date) -> dict:
	"""The Member State, the date, the provision and the message for a sale of the Union scheme without a recorded
	rate."""
	return {
		"member_state": where,
		"date": on.isoformat(),
		"provision": oss_rules.scheme(on).source,
		"message": _("{0} has no rate of {1} on {2}; record the rates of that Member State.").format(
			oss_books.RATE_DOCTYPE, where, on.isoformat()
		),
	}


def read_invoice(doc) -> frappe._dict:
	"""The fields of a Sales Invoice document not submitted with their facts, as oss_books.invoices returns a submitted
	one. The fields written by the submission are left out: an amendment holds those of the cancelled invoice."""
	stored = (STORED_COUNTRY_FIELD, STORED_PROOF_FIELD)
	invoice = frappe._dict({f: doc.get(f) for f in oss_books.invoice_fields() if f not in stored})
	invoice.name = doc.name
	return oss_books.add_facts([invoice])[0]


def empty_stored_facts(doc, method=None) -> None:
	"""Empties the fields written by the submission before a draft is saved or submitted. An amendment, which Frappe
	copies with its no_copy fields, holds no fact of the cancelled invoice in them, also when a submission with the flag
	ignore_validate writes none."""
	doc.update({STORED_COUNTRY_FIELD: None, STORED_PROOF_FIELD: 0})
	for item in doc.items:
		item.update(dict.fromkeys(STORED_FACTS.values()))


def store_customer_facts(doc, method=None) -> None:
	"""Writes the customer's country and the proof of its business status to a Sales Invoice at its submission. The
	country is that of the invoice address, else the one entered, else that of the customer's primary address or of the
	evidence of its location; an entered one is removed beside an invoice address. A later change of the customer leaves
	the place of supply of the invoice unchanged."""
	if doc.get("customer_address"):
		doc.set(CUSTOMER_COUNTRY_FIELD, None)
	invoice = read_invoice(doc)
	doc.set(STORED_COUNTRY_FIELD, oss_books.country_name(invoice.country))
	doc.set(STORED_PROOF_FIELD, cint(invoice.proof))


def store_item_facts(doc, method=None) -> None:
	"""Writes the kind of supply and the facts of each row of a Sales Invoice at its submission to STORED_FACTS: those
	entered on the row or of its Item, for a credit note or debit note those of the row it corrects. A later change of
	the Item leaves the place of supply of the invoice unchanged."""
	rows = [row_of(doc, item) for item in doc.items]
	for item, found in zip(doc.items, oss_books.rows_facts(rows, *oss_books.corrections([doc])), strict=True):
		values = {SUPPLY_KIND_FIELD: found["kind"], **{f: found[f] for f in ITEM_FACTS}}
		item.update({STORED_FACTS[f]: value for f, value in values.items()})


def invoice_lines(doc, invoice) -> tuple[list[Line], dict]:
	"""The lines of a Sales Invoice document read by read_invoice, and per line key its item rows."""
	rows = {}
	items = [row_of(doc, item) for item in doc.items]
	return oss_books.lines_of({doc.name: invoice}, items, rows, oss_books.corrections([doc])), rows


def row_of(doc, item) -> frappe._dict:
	"""An item row of a document not submitted: the facts entered on it, without those written by the submission. The
	mark of a fixed asset is read from the Item."""
	return frappe._dict(
		{
			"name": item.name,
			"parent": doc.name,
			"idx": item.idx,
			"item_code": item.item_code,
			"base_net_amount": item.base_net_amount,
			"sales_invoice_item": item.get("sales_invoice_item"),
			**{f: item.get(f) for f in (SUPPLY_KIND_FIELD, *ITEM_FACTS)},
		}
	)


def unrated_rows(doc) -> list[str]:
	"""A message for each row of a Sales Invoice carrying the Item Tax Template of a rate outside place.MALTA_BY_RATE
	without an exemption on the row or its Item; the report "VAT Return Malta" leaves such a row out of the return. A
	row of a credit note or debit note with the Item Tax Template of a row it may correct gets none."""
	abbr = frappe.get_cached_value("Company", doc.company, "abbr")
	unrated = {
		f"{ITEM_TAX_TITLE.format(rate=rate)} - {abbr}"
		for rate in ITEM_TAX_RATES
		if rate not in place.MALTA_BY_RATE
	}
	marked = [row for row in doc.items if row.get("item_tax_template") in unrated]
	if not marked:
		return []
	of_item = oss_books.item_facts([row.item_code for row in marked])
	facts = oss_books.rows_facts([row_of(doc, row) for row in marked], *oss_books.corrections([doc]))
	found = [
		row
		for row, of_row in zip(marked, facts, strict=True)
		if not (row.get(EXEMPTION_FIELD) or (of_item.get(row.item_code) or {}).get(EXEMPTION_FIELD))
		and row.item_tax_template not in {original.item_tax_template for original in of_row["corrected"]}
	]
	return [
		_(
			"Row {0}: the Item Tax Template {1} without an exemption; name the exemption in the fields Malta "
			"VAT Exemption and Malta VAT Exemption Item of the row or of the Item."
		).format(row.idx, row.item_tax_template)
		for row in found
	]


def check_submission(doc, method=None) -> None:
	"""Stops the submission of a Sales Invoice of a company registered under Article 10 or Article 11 on the posting
	date when its tax category is missing or does not fit the place of supply of a line, when a Malta OSS VAT Rate is
	missing for a line of the Union scheme, and an invoice of a Malta rate category under Article 10 with a row of
	unrated_rows. A credit note or debit note has the tax category of the submitted invoice it corrects; for an original
	without one the rules, the article and the registration under the Union scheme on the date of the original decide. In
	a category of the Union scheme it is stopped as well when a row corrects one of several rows in different states.
	Left out, each for the reason in docs/place-of-supply.md: an invoice marked Tax as Invoiced, an opening invoice, a
	consolidated invoice of POS Invoices, a company without such a registration, and a line whose place the app does
	not decide."""
	if cint(doc.get(AS_INVOICED_FIELD)) or doc.get("is_opening") == "Yes" or cint(doc.get("is_consolidated")):
		return
	record = registration.get(doc.company)
	if record is None:
		return
	on = getdate(doc.posting_date)
	invoice = read_invoice(doc)
	if not invoice.against and oss_books.article_on(record, on) is None:
		return
	category = doc.get("tax_category") or ""
	booked, by_name, _record = oss_books.seller(doc.company, on.year, [invoice.against])
	own, rows = invoice_lines(doc, invoice)
	seller = Seller(
		[*(line for line in booked.lines if line.invoice != doc.name), *own],
		booked.options,
		booked.registrations,
		booked.goods_options,
		booked.originals,
	)
	recorded = oss_books.rates() if category in UNION_SCHEME else []
	problems, incomplete = [], []
	article = None
	for line in own:
		basis = oss_books.basis(seller, by_name, record, line)
		article = basis.article
		if article is None:
			continue
		numbers = ", ".join(str(row.idx) for row in rows.get(line.key, []))
		states = oss_books.supply_states(seller, line) if category in UNION_SCHEME else {}
		if len(states) > 1:
			incomplete.append(
				_(
					"Rows {0} ({1}): the row of {2} corrected by this credit note or debit note is not identified, and "
					"the possible rows take place in more than one state: {3}. The return of the Union scheme needs "
					"the Member State: create the credit note from {2} with Create > Return / Credit Note, or enter "
					"Malta Supply Kind and the facts of the corrected row on the item row."
				).format(numbers, line.kind, line.against, oss_books.state_names(states))
			)
		if basis.category:
			if category != basis.category:
				problems.append(
					_(
						"Rows {0} ({1}): the invoice corrects {2}, which has the tax category {3}; expected the same "
						"tax category."
					).format(numbers, line.kind, basis.original, basis.category)
				)
			continue
		found, _reason, _fact = decide(seller, line)
		if found is None:
			continue
		fitting = basis.categories(found)
		if category in fitting:
			dated = basis.supply.posting_date
			if category in UNION_SCHEME and not oss.rates_on(
				recorded, oss_rules.vat_code(found.where), dated
			):
				incomplete.append(
					_("Rows {0} ({1}): {2}").format(
						numbers, line.kind, missing_rate(found.where, dated)["message"]
					)
				)
			continue
		expected = basis.expected(found)
		others = [name for name in fitting if name != expected]
		problems.append(
			_("Rows {0} ({1}): place of supply {2} by {3}; expected tax category {4}{5}.").format(
				numbers,
				line.kind,
				where_text(found),
				found.exemption_source or found.source,
				expected,
				_(", also fitting {0}").format(" or ".join(others)) if others else "",
			)
		)
	if article == 10 and category in place.MALTA_10:
		incomplete += unrated_rows(doc)
	if problems or incomplete:
		head = (
			_("The tax category {0} does not fit the place of supply:").format(category)
			if category
			else _("The invoice has no tax category; the place of supply of its lines gives:")
		)
		frappe.throw(
			"<br>".join(
				[
					*([head, *problems] if problems else []),
					*incomplete,
					_(
						"Choose a fitting tax category, check the facts in the section Place of Supply and on the "
						"item rows, or mark the invoice Tax as Invoiced."
					),
				]
			),
			title=_("Tax category"),
		)


def where_text(found: place.Place) -> str:
	if found.where == MALTA:
		return _("Malta")
	if found.where == OUTSIDE_EU:
		return _("outside the EU")
	return found.where
