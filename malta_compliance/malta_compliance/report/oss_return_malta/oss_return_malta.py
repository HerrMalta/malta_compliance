"""Return of the Union scheme for a calendar quarter (Mini One Stop Shop until 2021-06-30, One Stop Shop from
2021-07-01), computed from the invoice lines with a tax category of the Union scheme (docs/oss.md): per part and
Member State of the lines the rates with taxable amount and VAT, the corrections of earlier quarters, the balance per
Member State and the total payable. The note under the report lists the due date, the sales not counted, the
amendments of returns of the Mini One Stop Shop, the registration and the movements of 2230 Output VAT OSS.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt

from malta_compliance.tax.rules import NotCovered
from malta_compliance.vat import oss, oss_books, oss_rules, registration
from malta_compliance.vat.place import within
from malta_compliance.vat.return_form import money

QUARTERS = ("Q1", "Q2", "Q3", "Q4")
MAX_NAMES = 10


def execute(filters=None):
	filters = frappe._dict(filters or {})
	for doctype in ("Sales Invoice", "GL Entry"):
		frappe.has_permission(doctype, "read", throw=True)
	year = cint(filters.year)
	if year < 1000:
		frappe.throw(_("Year {0} is not a calendar year with four digits.").format(filters.year))
	if filters.quarter not in QUARTERS:
		frappe.throw(_("Quarter {0} is none of {1}.").format(filters.quarter, ", ".join(QUARTERS)))
	number = QUARTERS.index(filters.quarter) + 1
	first, last = oss_rules.quarter_bounds(year, number)
	try:
		result = oss.compute(oss_books.union_sales(filters.company, first, last), oss_books.rates(), year, number)
	except NotCovered as e:
		frappe.throw(str(e))
	return columns(filters), rows(result, filters), "<br>".join(notes(filters.company, result, first, last))


def columns(filters) -> list[dict]:
	result = [
		{"fieldname": "line", "label": _("Line"), "fieldtype": "Data", "width": 360},
		{"fieldname": "state", "label": _("Member State"), "fieldtype": "Data", "width": 110},
		{"fieldname": "rate_type", "label": _("Rate Type"), "fieldtype": "Data", "width": 100},
		{"fieldname": "rate", "label": _("Rate"), "fieldtype": "Percent", "width": 80},
		{"fieldname": "base", "label": _("Taxable Amount"), "fieldtype": "Currency", "width": 140},
		{"fieldname": "vat", "label": _("VAT"), "fieldtype": "Currency", "width": 130},
	]
	if cint(filters.show_invoices):
		result += [
			{"fieldname": "posting_date", "label": _("Date"), "fieldtype": "Date", "width": 100},
			{
				"fieldname": "voucher_no",
				"label": _("Invoice"),
				"fieldtype": "Link",
				"options": "Sales Invoice",
				"width": 170,
			},
		]
	return result


def section(label: str) -> dict:
	return {"key": "", "line": label, "kind": "section", "indent": 0, "bold": 1}


def invoice_rows(sales, indent: int, with_base: bool = True) -> list[dict]:
	return [
		{
			"key": "",
			"line": sale.party,
			"kind": "invoice",
			"indent": indent,
			"bold": 0,
			"posting_date": sale.posting_date,
			"voucher_no": sale.name,
			"base": flt(sale.net / 100, 2) if with_base else None,
			"vat": flt(sale.vat / 100, 2),
		}
		for sale in sales
	]


def rows(result: oss.Return, filters) -> list[dict]:
	"""The parts of the return. Rows carry a key for scripts reading the report: supply, state_total, correction,
	balance, total."""
	show = cint(filters.show_invoices)
	out = []
	for part, label in oss.PARTS:
		keys = sorted(k for k in result.supplies if k[0] == part)
		if not keys:
			continue
		out.append(section(_("Part 2: {0}, {1}").format(_(label), result.label)))
		for state in sorted({k[1] for k in keys}):
			of_state = [k for k in keys if k[1] == state]
			for key in of_state:
				net, vat = result.supplies[key]
				out.append(
					{
						"key": "supply",
						"line": _("Supplies at the {0} rate").format(_(key[2])) if key[2] else _("Supplies"),
						"kind": "supply",
						"indent": 1,
						"bold": 0,
						"state": state,
						"rate_type": _(key[2]) if key[2] else "",
						"rate": key[3],
						"base": flt(net / 100, 2),
						"vat": flt(vat / 100, 2),
					}
				)
				if show:
					out += invoice_rows(result.entries[key], 2)
			out.append(
				{
					"key": "state_total",
					"line": _("Total VAT payable for {0}").format(state),
					"kind": "total",
					"indent": 1,
					"bold": 1,
					"state": state,
					"vat": flt(sum(result.supplies[k][1] for k in of_state) / 100, 2),
				}
			)
	if result.corrections:
		out.append(section(_("Part 3: corrections of earlier returns")))
		for key in sorted(result.corrections):
			year, number, state = key
			out.append(
				{
					"key": "correction",
					"line": _("Correction of {0}").format(oss_rules.quarter_label(year, number)),
					"kind": "correction",
					"indent": 1,
					"bold": 0,
					"state": state,
					"vat": flt(result.corrections[key] / 100, 2),
				}
			)
			if show:
				out += invoice_rows(result.correction_entries[key], 2)
	out.append(section(_("Part 4: balance per Member State of consumption")))
	for state, vat in result.balances.items():
		out.append(
			{
				"key": "balance",
				"line": _("Balance for {0}").format(state) + (_(" (reimbursed by {0})").format(state) if vat < 0 else ""),
				"kind": "balance",
				"indent": 1,
				"bold": 0,
				"state": state,
				"vat": flt(vat / 100, 2),
			}
		)
	out.append(
		{
			"key": "total",
			"line": _("Part 5: total VAT due for all Member States, payable by {0}").format(
				frappe.format(result.due, {"fieldtype": "Date"})
			),
			"kind": "final",
			"indent": 0,
			"bold": 1,
			"vat": flt(result.total / 100, 2),
		}
	)
	out[0]["period_label"] = f"{result.scheme.name} {result.label}"
	return out


def listed(names: list[str]) -> str:
	text = ", ".join(names[:MAX_NAMES])
	if len(names) > MAX_NAMES:
		text += " " + _("and {0} more").format(len(names) - MAX_NAMES)
	return text


def notes(company: str, result: oss.Return, first, last) -> list[str]:
	lines = [
		_(
			"{0} {1}: submitted Sales Invoices of {2} dated {3} to {4} with a tax category of the Union scheme; {5} "
			"counted. Due on {6}. Source: {7}."
		).format(
			result.scheme.name,
			result.label,
			company,
			frappe.format(first, {"fieldtype": "Date"}),
			frappe.format(last, {"fieldtype": "Date"}),
			len({sale.name for sale in result.counted}),
			frappe.format(result.due, {"fieldtype": "Date"}),
			result.scheme.source,
		)
	]
	record = registration.get(company)
	registered = registration.periods(record, registration.UNION_SCHEME) if record else []
	uncovered = list(
		dict.fromkeys(
			sale.name
			for sale in result.counted
			if not within(registered, sale.against_date or sale.posting_date)
		)
	)
	if not registered:
		lines.append(_("The Malta VAT Registration of {0} lists no registration under the Union scheme.").format(company))
	elif uncovered:
		lines.append(
			_("Counted sales outside the registration under the Union scheme: {0}.").format(listed(uncovered))
		)
	drafts = oss_books.union_drafts(company, first, last)
	if drafts:
		lines.append(_("Drafts dated in the quarter, not in the return until submitted: {0}.").format(listed(drafts)))
	for sale, (year, number) in result.amendments:
		lines.append(
			_("{0} amends the return {1} of the Mini One Stop Shop by {2} for {3}; it is not part of this return.").format(
				sale.name, oss_rules.quarter_label(year, number), money(sale.vat), sale.state
			)
		)
	for sale in result.late:
		lines.append(
			_(
				"{0} corrects a quarter whose correction period of {1} years has ended: VAT {2} to be settled with "
				"{3} directly."
			).format(sale.name, oss_rules.CORRECTION_YEARS, money(sale.vat), sale.state)
		)
	lines += result.notes
	if result.refunds:
		lines.append(
			_("Negative balances are not set off; each Member State reimburses its amount: {0}.").format(
				", ".join(f"{state} {money(amount)}" for state, amount in result.refunds.items())
			)
		)
	opening, moved = oss_books.union_movements(company, first, result.due)
	quarter_vat = sum(sale.vat for sale in result.counted)
	lines.append(
		_(
			"2230 Output VAT OSS: balance before the quarter {0}; VAT of the counted sales {1}; payments and refunds "
			"posted from the start of the quarter to the due date: {2}."
		).format(
			money(-opening),
			money(quarter_vat),
			listed([f"{on} {voucher} ({money(amount)})" for on, amount, _type, voucher in moved]) or _("none"),
		)
	)
	lines.append(
		_(
			"In the Maltese VAT return these sales are in box 2, supplies whose place of supply is outside Malta "
			"(docs/oss.md, \"Readings\"); their VAT is not Maltese VAT."
		)
	)
	warning = oss_rules.review_warning(result.year)
	if warning:
		lines.append(warning)
	return lines
