"""Reads the tasks of the report "Tax Calendar Malta" (rules.py, docs/tax-calendar.md) from the records of the
companies and Malta Taxpayers: the VAT returns and recapitulative statements of a registration under Article 10, the
OSS returns of the Union scheme, the declarations of Articles 11 and 12, the notices of payment of Article 12, the
income tax returns, and the payments of the report "Tax Payments Malta". A record "Malta Declaration" of the same
kind, party and period marks a declaration done; a filed return in the Malta Taxpayer marks the income tax return
of its basis year done. Only tasks due from the first listed day to the end of the year are read.
Whitelisted: record_declaration (dialog "Mark as Submitted"), calendar_file (download), to_do_count and
overdue_count (number cards of the workspace "Malta Compliance").

A user limited to one company of a Malta Taxpayer gets its income tax return without amounts and none of its payments;
the names of its Malta Tax Year and Malta Declaration are left out when the user may not read them.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

import frappe
from frappe import _
from frappe.utils import cint, getdate, nowdate

from malta_compliance import rights
from malta_compliance.obligations import rules
from malta_compliance.tax import taxpayer as taxpayer_record
from malta_compliance.tax.rules import NotCovered
from malta_compliance.vat import (
	article12,
	declaration_books,
	oss,
	oss_books,
	oss_rules,
	recap_books,
	recap_rules,
	registration,
	return_form,
)
from malta_compliance.vat import books as vat_books

DECLARATION = "Malta Declaration"
SETTINGS = "Malta Compliance Settings"
REPORT = "Tax Calendar Malta"
DECLARATION_FIELDS = [
	"name",
	"kind",
	"company",
	"taxpayer",
	"period_from",
	"period_to",
	"submitted_on",
	"reference",
]
# The four-month periods of Class 2 contributions by their number.
CLASS2_MONTHS = {1: (1, 4), 2: (5, 8), 3: (9, 12)}


@dataclass
class Context:
	"""The run: the year shown, the day of the statuses, the window of due dates by law read (list_from to the end
	of the year), the days of the "due soon" window, the links per kind and the postponed due dates. amounts: per
	task key, a function computing the amount once the task is shown. notes: problems met while reading."""

	year: int
	today: date
	list_from: date
	days: int
	links: dict[str, tuple[str, str]]
	postponed: list[tuple[str, date, date]]
	amounts: dict = field(default_factory=dict)
	notes: list[str] = field(default_factory=list)

	@property
	def last(self) -> date:
		return date(self.year, 12, 31)

	def in_window(self, due: date) -> bool:
		return self.list_from <= due <= self.last


def context(year: int, today: date | None = None) -> Context:
	"""The run of a year from the settings."""
	values = frappe.db.get_singles_dict(SETTINGS)
	list_from = getdate(values.get("list_from")) if values.get("list_from") else date(year - 1, 1, 1)
	days = values.get("due_soon_days")
	days = rules.DEFAULT_DUE_SOON_DAYS if days in (None, "") else cint(days)
	links = {
		row.task: (row.url, row.label or row.url)
		for row in frappe.get_all(
			"Malta Online Service",
			filters={"parenttype": SETTINGS, "parent": SETTINGS},
			fields=["task", "url", "label"],
		)
	}
	postponed = [
		(row.task, getdate(row.due_by_law), getdate(row.postponed_to))
		for row in frappe.get_all(
			"Malta Postponed Due Date",
			filters={"parenttype": SETTINGS, "parent": SETTINGS},
			fields=["task", "due_by_law", "postponed_to"],
		)
	]
	return Context(year, today or getdate(nowdate()), list_from, days, links, postponed)


def companies(company: str | None) -> list[str]:
	"""The company of the filter, else every company with a Malta VAT Registration or listed in a Malta Taxpayer
	that the user may read."""
	if company:
		rights.check_company(company)
		return [company]
	names = set(frappe.get_all(registration.DOCTYPE, pluck="company"))
	names |= set(
		frappe.get_all(
			"Malta Tax Year Company", filters={"parenttype": taxpayer_record.DOCTYPE}, pluck="company"
		)
	)
	return sorted(name for name in names if name and frappe.has_permission("Company", "read", name))


def taxpayers(company: str | None) -> list[str]:
	"""The Malta Taxpayer listing the company of the filter, else every Malta Taxpayer the user may read."""
	if company:
		name = taxpayer_record.for_company(company)
		return [name] if name else []
	return [
		name
		for name in frappe.get_all(taxpayer_record.DOCTYPE, pluck="name", order_by="name")
		if frappe.has_permission(taxpayer_record.DOCTYPE, "read", name)
	]


def report_link(report: str, **filters) -> dict:
	return {"report": report, "filters": {key: value for key, value in filters.items() if value is not None}}


def vat_return_link(company: str, first: date, last: date) -> dict:
	for name in return_form.QUARTERS:
		if (first, last) == return_form.period_dates(first.year, name):
			return report_link("VAT Return Malta", company=company, year=first.year, period=name)
	return report_link(
		"VAT Return Malta",
		company=company,
		year=first.year,
		period=return_form.OTHER_DATES,
		from_date=first.isoformat(),
		to_date=last.isoformat(),
	)


def vat_return_amount(company: str, first: date, last: date):
	"""Box 42 of the return computed from the books, in cents, or None."""
	try:
		return vat_books.vat_return(company, first, last).result.amounts["42"][1]
	except frappe.ValidationError:
		return None


def vat_return_tasks(company: str, record, ctx: Context) -> list[rules.Task]:
	tasks = []
	lower = date(ctx.list_from.year - 1, 1, 1)
	for row in registration.rows(record, registration.ARTICLE_10):
		periods = rules.vat_return_periods(
			getdate(row.from_date) if row.from_date else None,
			getdate(row.to_date) if row.to_date else None,
			registration.return_months(row),
			getdate(row.first_period_end) if row.get("first_period_end") else None,
			lower,
			ctx.last,
		)
		for first, last in periods:
			due = rules.vat_return_due(last)
			if not ctx.in_window(due):
				continue
			task = rules.Task(
				rules.VAT_RETURN,
				company,
				_("VAT return {0}").format(return_form.period_label(first, last)),
				first,
				last,
				last + timedelta(days=1),
				due,
				company=company,
				prepare=vat_return_link(company, first, last),
			)
			if last < ctx.today:
				ctx.amounts[task.key] = lambda c=company, f=first, l=last: vat_return_amount(c, f, l)
			tasks.append(task)
	return tasks


def recap_task(company: str, year: int, period: str, statement=None) -> rules.Task | None:
	"""The statement of a period when the books hold supplies to declare in it, else None."""
	first, last, _quarterly = recap_rules.period_bounds(year, period)
	statement = statement or recap_books.statement(company, year, period)
	if not (statement.lines or statement.call_offs):
		return None
	return rules.Task(
		rules.RECAPITULATIVE_STATEMENT,
		company,
		_("Recapitulative statement {0}").format(recap_rules.period_label(year, period)),
		first,
		last,
		last + timedelta(days=1),
		recap_rules.due_date(last),
		company=company,
		note=_("{0} lines").format(len(statement.lines)),
		prepare=report_link("Recapitulative Statement Malta", company=company, year=year, period=period),
	)


def recap_tasks(company: str, record, ctx: Context) -> list[rules.Task]:
	"""Statements of the quarters, or of the months when the record asks for them or the goods exceed the
	threshold of a quarterly statement, for periods with supplies to declare."""
	tasks = []
	monthly = registration.recap_monthly(record)
	for year in range(ctx.list_from.year - 1, ctx.year + 1):
		for number in range(1, 5):
			first, last = oss_rules.quarter_bounds(year, number)
			if first > ctx.today or recap_rules.due_date(last) < ctx.list_from or last > ctx.last:
				continue
			try:
				rule = recap_rules.statement_rule(last)
			except NotCovered:
				continue
			if not any(registration.overlaps(record, article, first, last) for article in rule.registrations):
				continue
			if not monthly:
				period = recap_rules.QUARTERS[number - 1]
				statement = recap_books.statement(company, year, period)
				if statement.basis is None or statement.basis.allowed:
					task = recap_task(company, year, period, statement)
					if task and ctx.in_window(task.due):
						tasks.append(task)
					continue
			for month in range(first.month, first.month + 3):
				if date(year, month, 1) > ctx.today or recap_rules.due_date(
					rules.month_end(year, month)
				) < ctx.list_from:
					continue
				task = recap_task(company, year, recap_rules.MONTHS[month - 1])
				if task and ctx.in_window(task.due):
					tasks.append(task)
	return tasks


def oss_amount(company: str, year: int, number: int):
	first, last = oss_rules.quarter_bounds(year, number)
	try:
		return oss.compute(oss_books.union_sales(company, first, last), oss_books.rates(), year, number).total
	except NotCovered:
		return None


def oss_tasks(company: str, record, ctx: Context) -> list[rules.Task]:
	tasks = []
	for year in range(ctx.list_from.year - 1, ctx.year + 1):
		for number in range(1, 5):
			first, last = oss_rules.quarter_bounds(year, number)
			due = oss_rules.due_date(year, number)
			if not ctx.in_window(due) or not registration.overlaps(
				record, registration.UNION_SCHEME, first, last
			):
				continue
			task = rules.Task(
				rules.OSS_RETURN,
				company,
				_("OSS return {0}").format(oss_rules.quarter_label(year, number)),
				first,
				last,
				last + timedelta(days=1),
				due,
				company=company,
				prepare=report_link("OSS Return Malta", company=company, year=year, quarter=f"Q{number}"),
			)
			if last < ctx.today:
				ctx.amounts[task.key] = lambda c=company, y=year, n=number: oss_amount(c, y, n)
			tasks.append(task)
	return tasks


def annual_declaration_tasks(company: str, record, article: str, kind: str, report: str, ctx: Context):
	"""The declaration of each calendar year in which the company was registered under the article, for the days
	of the registration in that year."""
	tasks = []
	for year in range(ctx.list_from.year - 2, ctx.year):
		year_first, year_last = date(year, 1, 1), date(year, 12, 31)
		for row in registration.overlaps(record, article, year_first, year_last):
			first, last = registration.bounds(row)
			first, last = max(first, year_first), min(last, year_last)
			task = rules.Task(
				kind,
				company,
				_("{0} {1}").format(_(kind), year),
				first,
				last,
				last + timedelta(days=1),
				rules.declaration_due(kind, first, last),
				company=company,
				prepare=report_link(report, company=company, year=year),
			)
			if ctx.in_window(task.due):
				tasks.append(task)
	return tasks


def article_12_notice_tasks(company: str, record, ctx: Context) -> list[rules.Task]:
	"""The notices of payment of Article 12 due in the window, done when the payments on 2220 cover them."""
	if not registration.rows(record, registration.ARTICLE_12):
		return []
	from malta_compliance.malta_compliance.report.vat_article_12_malta import vat_article_12_malta

	first = vat_article_12_malta.first_day(record)
	documents = declaration_books.documents(company, first, max(ctx.last, ctx.today))
	try:
		entries = article12.notices(documents)
	except NotCovered as e:
		named = rights.Named(company, [("Purchase Invoice", document.name) for document in documents])
		ctx.notes.append(f"{company}: {named.text(str(e))}")
		return []
	payments = declaration_books.payments(company, first, ctx.today)
	settled, _excess = article12.settle(entries, [(paid_on, amount) for paid_on, amount, *_rest in payments])
	readable = rights.readable("Purchase Invoice", company, [item.notice.document.name for item in settled])
	tasks = []
	for item in settled:
		notice = item.notice
		if not ctx.in_window(notice.due):
			continue
		tasks.append(
			rules.Task(
				rules.ARTICLE_12_NOTICE,
				company,
				_("Notice of payment Article 12: {0}, {1}").format(notice.document.party, notice.document.name)
				if notice.document.name in readable
				else _("Notice of payment Article 12"),
				notice.received,
				notice.received,
				notice.received,
				notice.due,
				company=company,
				amount=item.open if item.open > 0 else notice.vat,
				done=item.open <= 0,
				done_on=item.paid_on,
				prepare=report_link("VAT Article 12 Malta", company=company, year=notice.received.year),
			)
		)
	return tasks


def company_tasks(company: str, ctx: Context) -> list[rules.Task]:
	record = registration.get(company)
	if record is None:
		return []
	tasks = vat_return_tasks(company, record, ctx)
	tasks += recap_tasks(company, record, ctx)
	tasks += oss_tasks(company, record, ctx)
	tasks += annual_declaration_tasks(
		company,
		record,
		registration.ARTICLE_11,
		rules.ARTICLE_11_DECLARATION,
		"VAT Declaration Article 11 Malta",
		ctx,
	)
	tasks += annual_declaration_tasks(
		company, record, registration.ARTICLE_12, rules.ARTICLE_12_DECLARATION, "VAT Article 12 Malta", ctx
	)
	tasks += article_12_notice_tasks(company, record, ctx)
	return tasks


def income_tax_return_tasks(master, ctx: Context) -> list[rules.Task]:
	first_year = taxpayer_record.first_year(master)
	if first_year is None:
		return []
	filed = {cint(row.basis_year) for row in master.returns}
	tasks = []
	for basis in range(max(first_year, ctx.list_from.year - 2), ctx.year):
		due = rules.income_tax_return_due(basis)
		if not ctx.in_window(due):
			continue
		saved = frappe.db.get_value("Malta Tax Year", {"taxpayer": master.name, "basis_year": str(basis)})
		prepare = {}
		if saved and frappe.has_permission("Malta Tax Year", "read", saved):
			prepare = report_link("Income Tax Computation Malta", malta_tax_year=saved)
		elif not saved and frappe.has_permission(taxpayer_record.DOCTYPE, "read", master):
			prepare = {"doctype": taxpayer_record.DOCTYPE, "name": master.name}
		task = rules.Task(
			rules.INCOME_TAX_RETURN,
			master.name,
			_("Income tax return {0} (year of assessment {1})").format(basis, basis + 1),
			date(basis, 1, 1),
			date(basis, 12, 31),
			date(basis + 1, 1, 1),
			due,
			prepare=prepare,
		)
		if basis in filed:
			task.done = True
			task.note = _("Filed return entered in the Malta Taxpayer")
		tasks.append(task)
	return tasks


def payment_kind(pay_key: str) -> str | None:
	if pay_key == "settlement":
		return rules.TAX_SETTLEMENT
	if pay_key.startswith("pt:"):
		return rules.PROVISIONAL_TAX
	if pay_key.startswith("class2:"):
		return rules.CLASS2
	return None


def payment_tasks(master, company: str, ctx: Context) -> list[rules.Task]:
	"""The payments of "Tax Payments Malta" due in the window, done when nothing is open; none and a note per year
	when the user may not read the Malta Taxpayer."""
	from malta_compliance.malta_compliance.report.tax_payments_malta import tax_payments_malta

	years = range(ctx.list_from.year, ctx.year + 1)
	refused = _("Payments {0} of {1}: {2}")
	if not frappe.has_permission(taxpayer_record.DOCTYPE, "read", master):
		ctx.notes += [refused.format(year, master.name, _("not readable by the user")) for year in years]
		return []
	people = {"Self": master.taxpayer_name or master.name, "Spouse": master.spouse_name or _("Spouse")}
	tasks = []
	for year in years:
		try:
			_columns, data, _message = tax_payments_malta.execute(
				{"company": company, "year": year, "as_of": ctx.today}
			)
		except (frappe.ValidationError, frappe.PermissionError) as e:
			reason = frappe.utils.strip_html(str(e)) or _("not readable by the user")
			ctx.notes.append(refused.format(year, master.name, reason))
			continue
		for row in data:
			kind = payment_kind(row.get("pay_key") or "")
			if kind is None or row["amount"] <= 0:
				continue
			due = getdate(row["due"])
			if not ctx.in_window(due):
				continue
			if kind == rules.TAX_SETTLEMENT:
				first, last, possible = date(year - 1, 1, 1), date(year - 1, 12, 31), date(year, 1, 1)
			elif kind == rules.PROVISIONAL_TAX:
				first, last, possible = date(year, 1, 1), due, date(year, 1, 1)
			else:
				number = cint(row["pay_key"].rsplit(":", 1)[1])
				start, end = CLASS2_MONTHS[number]
				first, last = date(year, start, 1), rules.month_end(year, end)
				possible = first
			person = row["pay_key"].split(":")[1] if kind == rules.CLASS2 else ""
			done = row["open"] <= 0
			tasks.append(
				rules.Task(
					kind,
					master.name,
					row["payment"],
					first,
					last,
					possible,
					due,
					company=row.get("pay_company") or company,
					person=people.get(person, person),
					amount=round(row["amount" if done else "open"] * 100),
					done=done,
					done_on=getdate(row["paid_on"]) if row.get("paid_on") else None,
					prepare=report_link("Tax Payments Malta", company=company, year=year),
					pay_key=row["pay_key"],
				)
			)
	return tasks


def taxpayer_tasks(name: str, ctx: Context) -> list[rules.Task]:
	"""The income tax returns and payments of a Malta Taxpayer; the payments read under the company of the
	taxpayer's own trade, as "Tax Payments Malta" books provisional tax and the balance of the tax there."""
	master = frappe.get_doc(taxpayer_record.DOCTYPE, name)
	listed = [row.company for row in master.companies if row.person == "Self"] or [
		row.company for row in master.companies
	]
	if not listed:
		return []
	return income_tax_return_tasks(master, ctx) + payment_tasks(master, listed[0], ctx)


def mark_declarations(tasks: list[rules.Task]) -> None:
	"""Marks the declarations recorded in a Malta Declaration done, with the date of the record, and with its name and
	reference when the user may read it."""
	recorded = {}
	for row in frappe.get_all(DECLARATION, fields=DECLARATION_FIELDS):
		party = row.taxpayer if row.kind == rules.INCOME_TAX_RETURN else row.company
		recorded[(row.kind, party, getdate(row.period_from), getdate(row.period_to))] = row
	for task in tasks:
		if task.kind not in rules.DECLARATIONS:
			continue
		row = recorded.get((task.kind, task.party, task.first, task.last))
		if row:
			task.done = True
			task.done_on = getdate(row.submitted_on) if row.submitted_on else None
			task.note = ""
			if frappe.has_permission(DECLARATION, "read", row.name):
				task.reference = row.reference or ""
				task.declaration = row.name


def collect(company: str | None, ctx: Context) -> list[rules.Task]:
	"""Every task of the companies and taxpayers due by law in the window of the run."""
	tasks = []
	for name in companies(company):
		tasks += company_tasks(name, ctx)
	for name in taxpayers(company):
		tasks += taxpayer_tasks(name, ctx)
	mark_declarations(tasks)
	for task in tasks:
		task.postponed = rules.postponement(ctx.postponed, task.kind, task.due)
	return tasks


def shown(company: str | None, year: int, show_done: bool, today: date | None = None):
	"""The tasks shown for the year with their amounts, and the run."""
	frappe.has_permission(DECLARATION, "read", throw=True)
	ctx = context(year, today)
	tasks = rules.select(collect(company, ctx), year, ctx.list_from, show_done)
	for task in tasks:
		compute = ctx.amounts.get(task.key)
		if compute is not None and task.amount is None:
			task.amount = compute()
	return tasks, ctx


@frappe.whitelist(methods=["POST"])
def record_declaration(
	kind: str,
	period_from: str,
	period_to: str,
	company: str | None = None,
	taxpayer: str | None = None,
	submitted_on: str | None = None,
	reference: str | None = None,
	submitted_by: str | None = None,
	printout: str | None = None,
	remarks: str | None = None,
) -> str:
	"""Records a submitted declaration (dialog "Mark as Submitted" of the report) and returns its name."""
	doc = frappe.get_doc(
		{
			"doctype": DECLARATION,
			"kind": kind,
			"company": company,
			"taxpayer": taxpayer,
			"period_from": period_from,
			"period_to": period_to,
			"submitted_on": submitted_on,
			"reference": reference,
			"submitted_by": submitted_by or "Taxpayer",
			"printout": printout,
			"remarks": remarks,
		}
	)
	doc.insert()
	return doc.name


def describe(task: rules.Task, ctx: Context) -> str:
	parts = [
		_("Period: {0} to {1}").format(task.first.isoformat(), task.last.isoformat()),
		_("Possible from: {0}").format(task.possible_from.isoformat()),
		_("Due by law: {0}").format(task.due.isoformat()),
	]
	if task.postponed:
		parts.append(_("Postponed to: {0}").format(task.postponed.isoformat()))
	if task.kind in ctx.links:
		parts.append(_("Online: {0}").format(ctx.links[task.kind][0]))
	return "\n".join(parts)


@frappe.whitelist(methods=["GET"])
def calendar_file(company: str | None = None, year: int | str | None = None) -> None:
	"""The calendar file of the tasks not done of the report's selection."""
	year = cint(year) or getdate(nowdate()).year
	tasks, ctx = shown(company or None, year, show_done=False)
	stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
	content = rules.ics(tasks, stamp, ctx.days, lambda task: describe(task, ctx))
	frappe.response["filename"] = f"tax-calendar-{year}.ics"
	frappe.response["filecontent"] = content.encode("utf-8")
	frappe.response["content_type"] = "text/calendar"
	frappe.response["type"] = "download"


def count_card(statuses: tuple[str, ...]) -> dict:
	today = getdate(nowdate())
	try:
		tasks, ctx = shown(None, today.year, show_done=False, today=today)
	except frappe.PermissionError:
		return {"value": None, "fieldtype": "Int"}
	value = sum(1 for task in tasks if rules.status(task, today, ctx.days) in statuses)
	return {"value": value, "fieldtype": "Int", "route": ["query-report", REPORT]}


@frappe.whitelist()
def to_do_count(filters=None) -> dict:
	"""Number card "Tax Tasks To Do": tasks open, due soon or overdue in the current year."""
	return count_card(rules.TO_DO)


@frappe.whitelist()
def overdue_count(filters=None) -> dict:
	"""Number card "Tax Tasks Overdue"."""
	return count_card((rules.OVERDUE,))
