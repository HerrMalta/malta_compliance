"""The place-of-supply threshold of a calendar year (docs/oss.md) with the options and the Union scheme, and per sale
line of the year its place of supply, the check of its tax category and of the evidence of the customer's location
(docs/place-of-supply.md). A credit note or debit note has the place and the tax category of the invoice it corrects.
The note under the report lists the sales to check and the invoices marked Tax as Invoiced.

The threshold counts every sale of the company; a row or a name of an invoice is shown only when the user may read
the Sales Invoice, and the note states the number of rows left out.
"""

from datetime import date

import frappe
from frappe import _
from frappe.utils import cint, flt

from malta_compliance.setup.vat import AS_INVOICED_FIELD
from malta_compliance.tax.rules import NotCovered
from malta_compliance.vat import oss_books, oss_rules, place, registration
from malta_compliance.vat.categories import UNION_SCHEME
from malta_compliance.vat.oss_rules import GOODS, MALTA, OUTSIDE_EU, TBE
from malta_compliance.vat.return_form import money

MAX_NAMES = 10


def execute(filters=None):
	filters = frappe._dict(filters or {})
	for doctype in ("Sales Invoice", "Item"):
		frappe.has_permission(doctype, "read", throw=True)
	oss_books.check_company(filters.company)
	year = cint(filters.year)
	if year < 1000:
		frappe.throw(_("Year {0} is not a calendar year with four digits.").format(filters.year))
	seller, invoices, record = oss_books.seller(filters.company, year)
	state = seller.year(year)
	named = [name for line in seller.by_year(year) for name in (line.invoice, line.against)]
	readable = oss_books.readable("Sales Invoice", filters.company, named)
	checked = check(seller, invoices, record, year, readable)
	return (
		columns(),
		rows(seller, state, checked, filters, readable),
		"<br>".join(notes(seller, state, checked, record, year, readable, filters)),
	)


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
		{"fieldname": "expected", "label": _("Expected Category"), "fieldtype": "Data", "width": 260},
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


def check(seller, invoices, record, year: int, readable: set[str]) -> list[dict]:
	"""Per line of the year: its place of supply, the categories that fit with the expected one, the mark Tax as
	Invoiced, and the evidence check of a service of item 10 to a consumer whose place of supply is outside Malta.
	The category of a line is not checked for a company without a registration under Article 10 or Article 11 on
	its date and for an invoice consolidated from POS Invoices, as at the submission of the invoice. A line correcting
	an invoice is checked against the tax category of that invoice, or, when it has none, by the rules of its date; the
	evidence belongs to the corrected invoice. In a category of the Union scheme the place of a line correcting one of
	several rows in different states is not decided."""
	of_year = seller.by_year(year)
	items = oss_books.evidence(line.invoice for line in of_year if place.is_tbe_consumer(line))
	found = []
	for line in of_year:
		invoice = invoices[line.invoice]
		entry = {
			"line": line,
			"category": invoice.tax_category or "",
			"place": None,
			"expected": None,
			"as_invoiced": bool(cint(invoice.get(AS_INVOICED_FIELD))),
			"problems": [],
			"note": "",
		}
		states = oss_books.supply_states(seller, line) if entry["category"] in UNION_SCHEME else {}
		try:
			entry["place"] = seller.place(line)
			reason = oss_books.unidentified(line, states)
		except (NotCovered, place.MissingFact) as e:
			reason = str(e)
		if reason:
			entry["place"] = None
			for name in {line.against, seller.corrected(line).invoice} - {None, *readable}:
				reason = reason.replace(name, _("the invoice it corrects"))
			entry["problems"].append(_("place not decided: {0}").format(reason))
		basis = oss_books.basis(seller, invoices, record, line)
		known = entry["place"] is not None or bool(basis.category)
		if known and basis.article is None:
			entry["note"] = _("category not checked: no registration under Article 10 or Article 11")
		elif known and cint(invoice.get("is_consolidated")):
			entry["note"] = _("category not checked: consolidated from POS Invoices")
		elif known:
			fitting = basis.categories(entry["place"])
			if entry["category"] in fitting:
				entry["expected"] = entry["category"]
			else:
				entry["expected"] = basis.expected(entry["place"])
				label = _("tax as invoiced") if entry["as_invoiced"] else _("category does not fit")
				text = _("{0}; expected {1}").format(label, " or ".join(fitting))
				if basis.category:
					text += _(", the category of {0}").format(
						basis.original if basis.original in readable else _("the invoice it corrects")
					)
				entry["problems"].append(text)
		abroad = entry["place"] is not None and entry["place"].consumer_abroad
		if abroad and not basis.registered:
			entry["problems"].append(
				_("VAT of {0} due there: no registration under the Union scheme").format(entry["place"].where)
			)
		# The evidence decides the tax only where it places the sale outside Malta (docs/oss.md, "Readings").
		outside = entry["place"] is not None and entry["place"].where != MALTA
		if place.is_tbe_consumer(line) and outside and line.net > 0 and basis.original is None:
			ok, reason = place.evidence_check(seller, line, items.get(line.invoice, []))
			if not ok:
				entry["problems"].append(_("evidence: {0}").format(reason))
		found.append(entry)
	return found


def section(label: str) -> dict:
	return {"line": label, "kind": "section", "indent": 0, "bold": 1}


def rows(seller, state, checked, filters, readable: set[str]) -> list[dict]:
	threshold = state.threshold
	out = [section(_("Place-of-supply threshold {0}").format(state.year))]
	if threshold is None:
		out.append(
			{
				"line": _("No threshold applies in {0}").format(state.year),
				"kind": "info",
				"indent": 1,
				"bold": 0,
			}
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
	out.append(section(_("Sales {0}").format(state.year)))
	totals = {line.key: total for line, total, _flag in state.running}
	for entry in checked:
		line = entry["line"]
		if not cint(filters.show_invoices) and not entry["problems"]:
			continue
		if line.invoice not in readable:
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
				"total": flt(totals[line.key] / 100, 2) if line.key in totals else None,
				"place": where_label(entry["place"]),
				"category": entry["category"],
				"expected": entry["expected"],
				"check": "; ".join(entry["problems"]) or entry["note"] or _("ok"),
			}
		)
	return out


def invoice_label(line) -> str:
	if line.kind == TBE:
		kind = _("Electronic service")
	elif line.kind == GOODS:
		kind = _("Goods") + (f" ({_(line.special)})" if line.special else "")
	else:
		kind = _("Service") + (f" ({_(line.rule)})" if line.rule else "")
	who = _("business") if line.taxable_customer else _("consumer")
	return f"{kind}, {who}"


def listed(names: list[str], hidden: int = 0) -> str:
	"""At most MAX_NAMES names, then the number of further names and of the names of invoices not readable by the
	user."""
	text = ", ".join(names[:MAX_NAMES])
	if len(names) > MAX_NAMES:
		text += " " + _("and {0} more").format(len(names) - MAX_NAMES)
	if hidden:
		text += (" " + _("and") + " " if text else "") + _("{0} not readable by the user").format(hidden)
	return text


def notes(seller, state, checked, record, year: int, readable: set[str], filters) -> list[str]:
	lines = []
	left_out = [
		entry
		for entry in checked
		if entry["line"].invoice not in readable and (cint(filters.show_invoices) or entry["problems"])
	]
	if left_out:
		lines.append(
			_(
				"Rows left out ({0}): lines of invoices not readable by the user; the threshold and its totals count them."
			).format(len(left_out))
		)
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
				_(
					"Exceeded in {0}: the place of supply is the customer's Member State for the whole of {1}."
				).format(year - 1, year)
			)
		elif state.crossing:
			lines.append(
				_(
					"Exceeded on {0} by {1}: the place of supply is the customer's Member State from that sale on, "
					"and for the whole of {2}."
				).format(
					state.crossing.posting_date,
					state.crossing.invoice
					if state.crossing.invoice in readable
					else _("an invoice not readable by the user"),
					year + 1,
				)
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

	def described(periods) -> str:
		texts = [
			_("from {0}").format(first) + (_(" until {0}").format(last) if last else "")
			for first, last in periods
		]
		return ", ".join(texts) or _("none")

	lines.append(
		_("Option for the customer's Member State: services {0}; goods {1}.").format(
			described(seller.options), described(seller.goods_options)
		)
		+ " "
		+ _("Union scheme: {0}.").format(
			(registration.described(record, registration.UNION_SCHEME) if record else "")
			or _("not registered")
		)
	)
	problems = [entry for entry in checked if entry["problems"]]
	if problems:
		shown = [entry["line"].invoice for entry in problems if entry["line"].invoice in readable]
		lines.append(
			_("Sales to check ({0}): {1}.").format(len(problems), listed(shown, len(problems) - len(shown)))
		)
	else:
		lines.append(_("Every sale has a fitting tax category and sufficient evidence."))
	marked = [entry for entry in checked if entry["as_invoiced"]]
	if marked:
		shown = [entry for entry in marked if entry["line"].invoice in readable]
		lines.append(
			_("Tax as Invoiced ({0}): {1}.").format(
				len(marked),
				listed(
					[
						f"{entry['line'].invoice} {entry['category']} ({_('expected')} {entry['expected'] or _('not decided')})"
						for entry in shown
					],
					len(marked) - len(shown),
				),
			)
		)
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
