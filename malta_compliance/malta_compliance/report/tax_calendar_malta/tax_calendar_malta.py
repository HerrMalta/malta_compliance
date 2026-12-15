"""Tax calendar of a calendar year (docs/tax-calendar.md): the declarations and payments due in the year and those
due earlier and not done, of one company or of every company and Malta Taxpayer, with the day from which each can
be done, its due date, a due date postponed by MTCA, its status today, the amount computed by the app, the report
that prepares it and the online service of its kind (obligations/books.py). Rows carry the kind, party and period
for the dialog "Mark as Submitted".
"""

import json

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, nowdate

from malta_compliance.obligations import books, rules
from malta_compliance.tax import rules as tax_rules
from malta_compliance.vat import recap_rules
from malta_compliance.vat import rules as vat_rules


def execute(filters=None):
	filters = frappe._dict(filters or {})
	year = cint(filters.year) or getdate(nowdate()).year
	if year < 1000:
		frappe.throw(_("Year {0} is not a calendar year with four digits.").format(filters.year))
	today = getdate(nowdate())
	tasks, ctx = books.shown(filters.company or None, year, bool(cint(filters.show_done)), today)
	return columns(), [row(task, ctx) for task in tasks], "<br>".join(notes(tasks, ctx))


def row(task: rules.Task, ctx: books.Context) -> dict:
	url, label = ctx.links.get(task.kind, ("", ""))
	return {
		"key": task.key,
		"status": rules.status(task, ctx.today, ctx.days),
		"due": task.due,
		"postponed": task.postponed,
		"task": task.label,
		"type": _("Payment") if task.is_payment else _("Declaration"),
		"party": task.person or task.party,
		"period": _("{0} to {1}").format(
			frappe.format(task.first, {"fieldtype": "Date"}), frappe.format(task.last, {"fieldtype": "Date"})
		),
		"possible_from": task.possible_from,
		"amount": flt(task.amount / 100, 2) if task.amount is not None else None,
		"done_on": task.done_on,
		"reference": task.reference or task.note,
		"declaration": task.declaration,
		"prepare": json.dumps(task.prepare) if task.prepare else "",
		"online": url,
		"online_label": label,
		"kind": task.kind,
		"company": task.company,
		"taxpayer": task.party if task.kind == rules.INCOME_TAX_RETURN else "",
		"period_from": task.first,
		"period_to": task.last,
		"is_payment": 1 if task.is_payment else 0,
		"done": 1 if task.done else 0,
		"action": "",
	}


def notes(tasks: list[rules.Task], ctx: books.Context) -> list[str]:
	lines = [
		_(
			"Tasks due in {0}, and tasks due earlier and not done, from {1}. Status on {2}; due soon: within {3} "
			"days of the due date (settings)."
		).format(
			ctx.year,
			frappe.format(ctx.list_from, {"fieldtype": "Date"}),
			frappe.format(ctx.today, {"fieldtype": "Date"}),
			ctx.days,
		)
	]
	kinds = {task.kind for task in tasks}
	if rules.VAT_RETURN in kinds:
		lines.append(
			_(
				"VAT return: due on the {0}th day of the second month after the end of the tax period ({1}); the "
				"MTCA portal accepts changes until the {2}nd day of that month. Amount: box 42 computed from the books, "
				"before an excess credit brought forward; negative is an excess credit."
			).format(rules.VAT_RETURN_DUE_DAY, rules.VAT_RETURN_SOURCE, rules.PORTAL_CHANGES_UNTIL_DAY)
		)
	if rules.RECAPITULATIVE_STATEMENT in kinds:
		lines.append(
			_(
				"Recapitulative statement: listed for a period with supplies to declare, due on the {0}th day of the "
				"following month (S.L. 406.14 reg. 3)."
			).format(recap_rules.DUE_DAY)
		)
	if rules.OSS_RETURN in kinds:
		lines.append(
			_(
				"OSS return: one per quarter, also without supplies, with the payment due by the last day of the "
				"following month. Amount: VAT payable to all Member States."
			)
		)
	if kinds & {rules.ARTICLE_11_DECLARATION, rules.ARTICLE_12_DECLARATION}:
		lines.append(
			_(
				"Declarations of Articles 11 and 12: due on {0} of the following year "
				"(docs/vat-articles-11-12.md)."
			).format(day_month(*vat_rules.DECLARATION_DUE))
		)
	if rules.INCOME_TAX_RETURN in kinds:
		lines.append(
			_(
				"Income tax return: due on 30 June of the year of assessment (S.L. 372.16); MTCA announces a later "
				"date most years, entered under Postponed Due Dates in the settings."
			)
		)
	if kinds & {rules.PROVISIONAL_TAX, rules.CLASS2, rules.TAX_SETTLEMENT}:
		lines.append(
			_(
				"Provisional tax and Class 2 contributions: due on {0}; the balance of the income tax on 30 June. "
				"Paid as booked, as in the report Tax Payments Malta."
			).format(", ".join(day_month(month, day) for month, day in tax_rules.PT_DUE))
		)
	missing = sorted(kind for kind in kinds if kind not in ctx.links)
	if missing:
		lines.append(
			_("No online service entered in the settings for: {0}.").format(", ".join(map(_, missing)))
		)
	lines += ctx.notes
	return lines


def day_month(month: int, day: int) -> str:
	"""A day of the year such as "15 March"."""
	return f"{day} {_(recap_rules.MONTHS[month - 1])}"


def columns() -> list[dict]:
	return [
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 130},
		{"fieldname": "due", "label": _("Due"), "fieldtype": "Date", "width": 105},
		{"fieldname": "postponed", "label": _("Postponed To"), "fieldtype": "Date", "width": 110},
		{"fieldname": "task", "label": _("Task"), "fieldtype": "Data", "width": 330},
		{"fieldname": "type", "label": _("Type"), "fieldtype": "Data", "width": 95},
		{"fieldname": "party", "label": _("Company / Person"), "fieldtype": "Data", "width": 150},
		{"fieldname": "period", "label": _("Period"), "fieldtype": "Data", "width": 190},
		{"fieldname": "possible_from", "label": _("Possible From"), "fieldtype": "Date", "width": 110},
		{"fieldname": "amount", "label": _("Amount"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "done_on", "label": _("Submitted / Paid On"), "fieldtype": "Date", "width": 130},
		{"fieldname": "reference", "label": _("Reference"), "fieldtype": "Data", "width": 160},
		{
			"fieldname": "declaration",
			"label": _("Malta Declaration"),
			"fieldtype": "Link",
			"options": "Malta Declaration",
			"width": 130,
		},
		{"fieldname": "prepare", "label": _("Prepare"), "fieldtype": "Data", "width": 110},
		{"fieldname": "online", "label": _("Online"), "fieldtype": "Data", "width": 160},
		{"fieldname": "action", "label": _("Action"), "fieldtype": "Data", "width": 150},
	]
