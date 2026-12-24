"""Recapitulative statement of intra-Community supplies for a calendar quarter or month, computed from the sales of
the listed tax categories, the sales marked as triangular trade and the records "Malta Recapitulative Entry"
(docs/recapitulative-statement.md): one line per Member State, triangular trade and VAT number of the customer with
the value of the goods and of the services, as on the MTCA portal, and the call-off stock of the period. The note
under the report gives the due date, the submission basis, the lines left out of the upload file, drafts and the
registration. "Pipe File" and "XML File" download the upload file (recap_books.download).

The figures count every document of the company; a row or a name of a document is shown only when the user may read it.
"""

import frappe
from frappe import _
from frappe.utils import cint

from malta_compliance import rights
from malta_compliance.tax.rules import NotCovered
from malta_compliance.vat import recap, recap_books, recap_rules


def execute(filters=None):
	filters = frappe._dict(filters or {})
	recap_books.check_permission(filters.company)
	year = cint(filters.year)
	if year < 1000:
		frappe.throw(_("Year {0} is not a calendar year with four digits.").format(filters.year))
	if filters.period not in recap_rules.PERIODS:
		frappe.throw(_("Period {0} is none of {1}.").format(filters.period, ", ".join(recap_rules.PERIODS)))
	try:
		result = recap_books.statement(filters.company, year, filters.period)
	except NotCovered as e:
		frappe.throw(str(e))
	label = recap_rules.period_label(year, filters.period)
	drafts = recap_books.drafts(filters.company, result.first, result.last)
	named = rights.Named(filters.company, documents(result, drafts))
	text = left_out(result, filters, named) + notes(filters.company, result, label, drafts, named)
	return columns(filters), rows(result, filters, label, named), "<br>".join(text)


def documents(result: recap.Statement, drafts: list[str]) -> set[tuple[str, str]]:
	"""(doctype, name) of every document the report can name; a draft with both doctypes read for the statement."""
	supplies = [supply for line in result.lines for supply in line.supplies]
	return {
		*((supply.voucher_type, supply.name) for supply in [*supplies, *result.not_counted]),
		*((recap_books.ENTRY_DOCTYPE, call_off.name) for call_off in result.call_offs),
		*((doctype, name) for doctype in ("Sales Invoice", recap_books.ENTRY_DOCTYPE) for name in drafts),
	}


def left_out(result: recap.Statement, filters, named: rights.Named) -> list[str]:
	if not cint(filters.show_invoices):
		return []
	supplies = [supply for line in result.lines for supply in line.supplies]
	lines = rights.left_out(sum((supply.voucher_type, supply.name) not in named for supply in supplies))
	unnamed = sum((recap_books.ENTRY_DOCTYPE, call_off.name) not in named for call_off in result.call_offs)
	if unnamed:
		lines.append(
			_("Rows of the call-off stock without a voucher ({0}): documents not readable by the user.").format(
				unnamed
			)
		)
	return lines


def columns(filters) -> list[dict]:
	result = [
		{"fieldname": "country", "label": _("Country"), "fieldtype": "Data", "width": 170},
		{"fieldname": "triangular", "label": _("Triangular Trade"), "fieldtype": "Data", "width": 110},
		{"fieldname": "vat_number", "label": _("VAT Number"), "fieldtype": "Data", "width": 150},
		{"fieldname": "name", "label": _("Name and Surname"), "fieldtype": "Data", "width": 300},
		{"fieldname": "goods", "label": _("Goods (EUR)"), "fieldtype": "Currency", "width": 130},
		{"fieldname": "services", "label": _("Services (EUR)"), "fieldtype": "Currency", "width": 130},
		{"fieldname": "remark", "label": _("Not in the Upload File"), "fieldtype": "Data", "width": 320},
	]
	if cint(filters.show_invoices):
		result += [
			{"fieldname": "posting_date", "label": _("Date"), "fieldtype": "Date", "width": 100},
			{"fieldname": "voucher_type", "label": _("Voucher Type"), "fieldtype": "Data", "hidden": 1},
			{
				"fieldname": "voucher_no",
				"label": _("Voucher"),
				"fieldtype": "Dynamic Link",
				"options": "voucher_type",
				"width": 170,
			},
		]
	return result


def euros(cents: int) -> float:
	return round(cents / 100, 2)


def line_row(line: recap.Line) -> dict:
	return {
		"kind": "line",
		"indent": 0,
		"bold": 0,
		"country": line.country.upper(),
		"triangular": _("YES") if line.triangular else _("NO"),
		"vat_number": line.vat_number,
		"name": line.name,
		"goods": euros(line.goods),
		"services": euros(line.services),
		"in_file": 1 if line.in_file else 0,
		"remark": " ".join(line.problems),
	}


def supply_rows(line: recap.Line, named: rights.Named) -> list[dict]:
	return [
		{
			"kind": "supply",
			"indent": 1,
			"bold": 0,
			"name": supply.party,
			"posting_date": supply.posting_date,
			"voucher_type": supply.voucher_type,
			"voucher_no": supply.name,
			"goods": euros(supply.goods) if line.triangular or not supply.triangular else 0,
			"services": euros(supply.services) if not line.triangular else 0,
		}
		for supply in line.supplies
		if (supply.voucher_type, supply.name) in named
	]


def rows(result: recap.Statement, filters, label: str, named: rights.Named) -> list[dict]:
	"""The lines of the statement, the total line of the portal and the call-off stock. Rows carry a kind for
	scripts reading the report: line, supply, total, section, call_off."""
	show = cint(filters.show_invoices)
	out = []
	for line in result.lines:
		out.append(line_row(line))
		if show:
			out += supply_rows(line, named)
	out.append(
		{
			"kind": "total",
			"indent": 0,
			"bold": 1,
			"country": _("Total number of completed lines: {0}").format(len(result.file_lines)),
			"name": _("Total amount (EUR)"),
			"goods": euros(result.goods),
			"services": euros(result.services),
		}
	)
	if result.call_offs:
		out.append({"kind": "section", "indent": 0, "bold": 1, "country": _("Call-off stock")})
		for call_off in result.call_offs:
			code = recap_rules.prefix(call_off.vat_number)
			out.append(
				{
					"kind": "call_off",
					"indent": 0,
					"bold": 0,
					"country": recap_rules.country_name(code).upper(),
					"triangular": _("NO"),
					"vat_number": call_off.vat_number,
					"name": call_off.party,
					"remark": _("Replaces {0}").format(call_off.replaced) if call_off.replaced else "",
					"posting_date": call_off.posting_date,
					"voucher_type": recap_books.ENTRY_DOCTYPE,
					"voucher_no": call_off.name if (recap_books.ENTRY_DOCTYPE, call_off.name) in named else None,
				}
			)
	out[0].update(
		{
			"period_label": label,
			"basis": _("Quarterly") if result.quarterly else _("Monthly"),
			"due": result.due,
			"company_vat": recap_books.own_vat_number(filters.company),
		}
	)
	return out


def date_text(value) -> str:
	return frappe.format(value, {"fieldtype": "Date"})


def basis_note(result: recap.Statement) -> str:
	basis = result.basis
	if basis is None:
		return _("Monthly statement (S.L. 406.14 reg. 3(1)).")
	if basis.allowed:
		return _(
			"Quarterly statement allowed: the goods of the quarter and of each of the four preceding quarters do not "
			"exceed {0} (S.L. 406.14 reg. 3(2) and (3))."
		).format(recap.money(basis.threshold * 100))
	where, value = basis.exceeded
	text = _(
		"Quarterly statement not allowed: the goods of {0} come to {1}, more than {2} (S.L. 406.14 reg. 3(2))."
	).format(where, recap.money(value), recap.money(basis.threshold * 100))
	if basis.months_due:
		month, due = basis.months_due
		text += " " + _(
			"A statement is due for each month of the quarter up to {0} by {1}, and a monthly statement after it."
		).format(month, date_text(due))
	else:
		text += " " + _("A statement is due for each month of the quarter.")
	return text


def registration_note(company: str, result: recap.Statement) -> str | None:
	found, record = recap_books.registrations(company, result.first, result.last)
	if record is None:
		return _("{0} has no Malta VAT Registration; the registrations are not checked.").format(company)
	required = [article for article in found if article in result.rule.registrations]
	if not required:
		return _(
			"In the period {0} holds no registration under {1}; it submits no recapitulative statement ({2})."
		).format(company, " / ".join(result.rule.registrations), result.rule.source)
	return None


def notes(
	company: str, result: recap.Statement, label: str, drafts: list[str], named: rights.Named
) -> list[str]:
	lines = [
		_(
			"{0}: submitted Sales Invoices of {1} dated {2} to {3} with the tax category {4} or marked as triangular "
			"trade, and the submitted Malta Recapitulative Entries; {5} lines in the upload file. Due on {6}. "
			"Source: {7}."
		).format(
			label,
			company,
			date_text(result.first),
			date_text(result.last),
			" / ".join(result.rule.categories),
			len(result.file_lines),
			date_text(result.due),
			result.rule.source,
		),
		basis_note(result),
	]
	registered = registration_note(company, result)
	if registered:
		lines.append(registered)
	left_out = [line for line in result.lines if not line.in_file]
	if left_out:
		lines.append(
			_("Lines not in the upload file, to be corrected first: {0}.").format(
				rights.listed([f"{line.vat_number or line.name}: {' '.join(line.problems)}" for line in left_out])
			)
		)
	if result.cancelled:
		lines.append(
			_("Supplies and credit notes of the period cancel out, nothing to declare: {0}.").format(
				rights.listed([line.vat_number for line in result.cancelled])
			)
		)
	if result.not_counted:
		lines.append(
			_("Sales of categories not listed on their date: {0}.").format(
				named.listed(
					[supply.name for supply in result.not_counted],
					[f"{supply.name} ({supply.category})" for supply in result.not_counted],
				)
			)
		)
	if drafts:
		lines.append(
			_("Drafts dated in the period, not in the statement until submitted: {0}.").format(
				named.listed(drafts)
			)
		)
	if result.call_offs:
		lines.append(
			_(
				"Call-off stock: the VAT number of the customer the goods are intended for is declared (S.L. 406.14 reg. "
				"3(4)). The form of the portal has no field for it and the upload file takes no line without a value; "
				"these lines are not in the upload file."
			)
		)
	lines.append(
		_(
			"Late statement: an administrative penalty of {0} euro for every month or part of a month, at most {1} "
			"per statement ({2})."
		).format(result.penalty.per_month, result.penalty.maximum, result.penalty.source)
	)
	warning = recap_rules.review_warning(result.last.year)
	if warning:
		lines.append(warning)
	return lines
