"""The place-of-supply threshold of a calendar year (docs/oss.md): the value of the telecommunications,
broadcasting and electronic services and of the distance sales of goods to consumers in other Member States in the
preceding and the current year, the sale by which the threshold is exceeded, the option and the Union scheme, and
per sale of these kinds its place of supply, whether its tax category fits, and whether the evidence of the
customer's location suffices. The note under the report lists the sales to check.
"""

from datetime import date

import frappe
from frappe import _
from frappe.utils import cint, flt

from malta_compliance.tax.rules import NotCovered
from malta_compliance.vat import oss_books, oss_rules, place, registration
from malta_compliance.vat.oss_rules import MALTA, OUTSIDE_EU, TBE
from malta_compliance.vat.return_form import money

MAX_NAMES = 10


def execute(filters=None):
	filters = frappe._dict(filters or {})
	for doctype in ("Sales Invoice", "Item"):
		frappe.has_permission(doctype, "read", throw=True)
	year = cint(filters.year)
	if year < 1000:
		frappe.throw(_("Year {0} is not a calendar year with four digits.").format(filters.year))
	seller, invoices, record = oss_books.seller(filters.company, year)
	state = seller.year(year)
	checked = check(seller, invoices, record, year)
	return columns(), rows(seller, state, checked, filters), "<br>".join(notes(seller, state, checked, record, year))


def columns() -> list[dict]:
	return [
		{"fieldname": "line", "label": _("Line"), "fieldtype": "Data", "width": 300},
		{"fieldname": "posting_date", "label": _("Date"), "fieldtype": "Date", "width": 100},
		{
			"fieldname": "voucher_no",
			"label": _("Invoice"),
			"fieldtype": "Link",
			"options": "Sales Invoice",
			"width": 170,
		},
		{"fieldname": "country", "label": _("Country"), "fieldtype": "Data", "width": 70},
		{"fieldname": "amount", "label": _("Net"), "fieldtype": "Currency", "width": 110},
		{"fieldname": "total", "label": _("Total"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "place", "label": _("Place of Supply"), "fieldtype": "Data", "width": 120},
		{"fieldname": "category", "label": _("Tax Category"), "fieldtype": "Data", "width": 260},
		{"fieldname": "check", "label": _("Check"), "fieldtype": "Data", "width": 320},
	]


def where_label(found) -> str:
	if found is None:
		return ""
	if found.where == MALTA:
		return _("Malta")
	if found.where == OUTSIDE_EU:
		return _("Outside the EU")
	return found.where


def check(seller, invoices, record, year: int) -> list[dict]:
	"""Per line of the year: its place of supply, the categories that fit, and the evidence check of a service of
	rule 1 to a consumer whose place of supply is outside Malta."""
	of_year = seller.by_year(year)
	items = oss_books.evidence(line.invoice for line in of_year if place.is_tbe_consumer(line))
	found = []
	for line in of_year:
		invoice = invoices[line.invoice]
		entry = {"line": line, "category": invoice.tax_category or "", "place": None, "problems": []}
		try:
			entry["place"] = seller.place(line)
		except (NotCovered, place.UnknownCountry) as e:
			entry["problems"].append(str(e))
		if entry["place"] is not None:
			article = oss_books.article_on(record, line.posting_date) or 10
			fitting = place.categories_for(entry["place"], line.kind, article, seller.registered(line.posting_date))
			if entry["category"] not in fitting:
				entry["problems"].append(_("category does not fit; expected {0}").format(" or ".join(fitting)))
			if entry["place"].consumer_abroad and not seller.registered(line.posting_date):
				entry["problems"].append(
					_("VAT of {0} due there: no registration under the Union scheme").format(entry["place"].where)
				)
		# The evidence decides the tax only where it places the sale outside Malta (docs/oss.md, "Readings").
		outside = entry["place"] is not None and entry["place"].where != MALTA
		if place.is_tbe_consumer(line) and outside and line.net > 0:
			ok, reason = place.evidence_check(seller, line, items.get(line.invoice, []))
			if not ok:
				entry["problems"].append(_("evidence: {0}").format(reason))
		found.append(entry)
	return found


def section(label: str) -> dict:
	return {"line": label, "kind": "section", "indent": 0, "bold": 1}


def rows(seller, state, checked, filters) -> list[dict]:
	threshold = state.threshold
	out = [section(_("Place-of-supply threshold {0}").format(state.year))]
	if threshold is None:
		out.append(
			{"line": _("No threshold applies in {0}").format(state.year), "kind": "info", "indent": 1, "bold": 0}
		)
	else:
		out += [
			{"line": _("Threshold"), "kind": "info", "indent": 1, "bold": 0, "total": threshold.amount},
			{
				"line": _("Preceding year {0}").format(state.year - 1),
				"kind": "info",
				"indent": 1,
				"bold": 0,
				"total": flt(state.preceding / 100, 2),
			},
			{
				"line": _("Year {0}").format(state.year),
				"kind": "total",
				"indent": 1,
				"bold": 1,
				"total": flt(state.total / 100, 2),
			},
		]
	tbe = seller.tbe_consumer_total(state.year)
	out.append(
		{
			"line": _("Electronic services to consumers, all countries (evidence limit)"),
			"kind": "info",
			"indent": 1,
			"bold": 0,
			"total": flt(tbe / 100, 2),
		}
	)
	out.append(section(_("Sales of electronic services and goods {0}").format(state.year)))
	totals = {(line.invoice, line.kind): total for line, total, _flag in state.running}
	for entry in checked:
		line = entry["line"]
		if not cint(filters.show_invoices) and not entry["problems"]:
			continue
		out.append(
			{
				"line": invoice_label(line),
				"kind": "invoice",
				"indent": 1,
				"bold": 0,
				"posting_date": line.posting_date,
				"voucher_no": line.invoice,
				"country": line.country,
				"amount": flt(line.net / 100, 2),
				"total": flt(totals[(line.invoice, line.kind)] / 100, 2)
				if (line.invoice, line.kind) in totals
				else None,
				"place": where_label(entry["place"]),
				"category": entry["category"],
				"check": "; ".join(entry["problems"]) or _("ok"),
			}
		)
	return out


def invoice_label(line) -> str:
	kind = _("Electronic service") if line.kind == TBE else _("Goods")
	who = _("business") if line.business else _("consumer")
	return f"{kind}, {who}"


def listed(names: list[str]) -> str:
	text = ", ".join(names[:MAX_NAMES])
	if len(names) > MAX_NAMES:
		text += " " + _("and {0} more").format(len(names) - MAX_NAMES)
	return text


def notes(seller, state, checked, record, year: int) -> list[str]:
	lines = []
	threshold = state.threshold
	if threshold:
		lines.append(
			_(
				"Threshold {0}: telecommunications, broadcasting and electronic services{1} to consumers in other "
				"Member States, net, in {2} and {3}: {4} and {5}. Source: {6}."
			).format(
				money(threshold.amount * 100),
				_(" and distance sales of goods") if threshold.goods else "",
				year - 1,
				year,
				money(state.preceding),
				money(state.total),
				threshold.source,
			)
		)
		if state.preceding_exceeded:
			lines.append(
				_("Exceeded in {0}: the place of supply is the customer's Member State for the whole of {1}.").format(
					year - 1, year
				)
			)
		elif state.crossing:
			lines.append(
				_(
					"Exceeded on {0} by {1}: the place of supply is the customer's Member State from that sale on, "
					"and for the whole of {2}."
				).format(state.crossing.posting_date, state.crossing.invoice, year + 1)
			)
		else:
			lines.append(_("Not exceeded: these sales take place in Malta unless the option applies."))
	else:
		rule = None
		try:
			rule = oss_rules.tbe_rule(date(year, 12, 31))
		except NotCovered:
			lines.append(_("The rules of the app cover the place of supply from 2010."))
		if rule:
			lines.append(_("No threshold in {0}; place of supply by {1}.").format(year, rule.source))
	options = [
		_("from {0}").format(first) + (_(" until {0}").format(last) if last else "") for first, last in seller.options
	]
	lines.append(
		_("Option for the customer's Member State: {0}.").format(", ".join(options) or _("none"))
		+ " "
		+ _("Union scheme: {0}.").format(
			(registration.described(record, registration.UNION_SCHEME) if record else "") or _("not registered")
		)
	)
	problems = [entry for entry in checked if entry["problems"]]
	if problems:
		lines.append(
			_("Sales to check ({0}): {1}.").format(
				len(problems), listed([entry["line"].invoice for entry in problems])
			)
		)
	else:
		lines.append(_("Every sale of these kinds has a fitting tax category and sufficient evidence."))
	lines.append(
		_(
			"Evidence of the customer's location, checked for electronic services to consumers taking place outside "
			"Malta: two non-contradictory items, or one item from a third party while these services stay within EUR "
			"100,000 in the year and the preceding year ({0})."
		).format(oss_rules.EVIDENCE_SOURCE)
	)
	warning = oss_rules.review_warning(year)
	if warning:
		lines.append(warning)
	return lines
