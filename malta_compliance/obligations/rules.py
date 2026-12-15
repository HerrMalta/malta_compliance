"""Tasks of the tax calendar (docs/tax-calendar.md): the declarations and payments of a company or a Malta Taxpayer,
each with its period, the first day on which it can be done, its due date by law, a postponed due date and its
status on a date; the VAT return periods of a registration under Article 10; the selection of the tasks shown for a
calendar year; and the calendar file (iCalendar, RFC 5545). No Frappe imports.
"""

from dataclasses import dataclass, field
from datetime import date, timedelta

from malta_compliance.tax import rules as tax_rules
from malta_compliance.vat import oss_rules, recap_rules
from malta_compliance.vat import rules as vat_rules

# Kinds of task. A declaration is done when a record "Malta Declaration" of its kind and period exists; a payment
# when the books show it paid.
VAT_RETURN = "VAT Return"
RECAPITULATIVE_STATEMENT = "Recapitulative Statement"
OSS_RETURN = "OSS Return"
ARTICLE_11_DECLARATION = "VAT Declaration Article 11"
ARTICLE_12_DECLARATION = "VAT Declaration Article 12"
INCOME_TAX_RETURN = "Income Tax Return"
ARTICLE_12_NOTICE = "VAT Notice of Payment Article 12"
TAX_SETTLEMENT = "Income Tax Settlement"
PROVISIONAL_TAX = "Provisional Tax"
CLASS2 = "Class 2 Contributions"

DECLARATIONS = (
	VAT_RETURN,
	RECAPITULATIVE_STATEMENT,
	OSS_RETURN,
	ARTICLE_11_DECLARATION,
	ARTICLE_12_DECLARATION,
	INCOME_TAX_RETURN,
)
PAYMENTS = (ARTICLE_12_NOTICE, TAX_SETTLEMENT, PROVISIONAL_TAX, CLASS2)
KINDS = DECLARATIONS + PAYMENTS

# Statuses in the order of urgency.
OVERDUE = "Overdue"
DUE_SOON = "Due soon"
OPEN = "Open"
NOT_YET = "Not yet possible"
DONE = "Done"
STATUSES = (OVERDUE, DUE_SOON, OPEN, NOT_YET, DONE)
TO_DO = (OVERDUE, DUE_SOON, OPEN)

# VAT return due on the 15th day of the second month following the month in which the tax period ends (VAT Act
# art. 27(1)). The MTCA portal accepts changes up to the 22nd day of that month (MTCA acknowledgement of a
# submission: "seven days extension after the actual date according to the law").
VAT_RETURN_DUE_DAY = 15
VAT_RETURN_SOURCE = "VAT Act art. 27(1)"
PORTAL_CHANGES_UNTIL_DAY = 22

# Lengths of a VAT tax period in months (VAT Act art. 17; S.L. 406.02 reg. 3 to 5).
RETURN_PERIOD_MONTHS = (1, 3, 12)

# Days before a due date from which an open task is "due soon", when the settings give none.
DEFAULT_DUE_SOON_DAYS = 14


def month_end(year: int, month: int) -> date:
	"""Last day of a month; month may lie outside 1 to 12 and moves the year."""
	year, month = year + (month - 1) // 12, (month - 1) % 12 + 1
	following = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
	return following - timedelta(days=1)


def add_month_ends(end: date, months: int) -> date:
	"""The last day of the month `months` months after the month of a date."""
	return month_end(end.year, end.month + months)


def vat_return_due(last: date) -> date:
	"""Due date of the VAT return of a tax period ending on the date (VAT Act art. 27(1))."""
	year, month = last.year + (last.month + 1) // 12, (last.month + 1) % 12 + 1
	return date(year, month, VAT_RETURN_DUE_DAY)


def income_tax_return_due(basis_year: int) -> date:
	"""Return date of a basis year: 30 June of the year of assessment (S.L. 372.16 rule 2(c)(ii))."""
	return date(basis_year + 1, *tax_rules.SETTLEMENT)


def declaration_due(kind: str, first: date, last: date) -> date:
	"""Due date by law of a declaration of the kind for the period first to last."""
	if kind == VAT_RETURN:
		return vat_return_due(last)
	if kind == RECAPITULATIVE_STATEMENT:
		return recap_rules.due_date(last)
	if kind == OSS_RETURN:
		return oss_rules.due_date(*oss_rules.quarter(last))
	if kind in (ARTICLE_11_DECLARATION, ARTICLE_12_DECLARATION):
		return vat_rules.declaration_due(last.year)
	if kind == INCOME_TAX_RETURN:
		return income_tax_return_due(last.year)
	raise ValueError(f"{kind} is no declaration.")


def aligned_end(on: date, months: int) -> date:
	"""The end of the tax period holding the date for periods aligned to the calendar: months for 1, calendar
	quarters for 3, the calendar year for 12."""
	if months == 12:
		return date(on.year, 12, 31)
	if months == 3:
		return month_end(on.year, ((on.month - 1) // 3 + 1) * 3)
	return month_end(on.year, on.month)


def vat_return_periods(
	first_day: date | None,
	last_day: date | None,
	months: int,
	first_end: date | None,
	lower: date,
	upper: date,
) -> list[tuple[date, date]]:
	"""The tax periods of a registration under Article 10 ending from lower to upper, as (first, last).
	first_day and last_day: the registration, None for an open end. months: the length of a tax period. first_end:
	the last day of the first tax period set by the Commissioner; without it the periods follow the calendar. A
	period is cut at the first and the last day of the registration."""
	if months not in RETURN_PERIOD_MONTHS:
		raise ValueError(f"A tax period of {months} months is none of {RETURN_PERIOD_MONTHS}.")
	end = first_end or aligned_end(first_day or lower, months)
	if first_day is None:
		while end < lower:
			end = add_month_ends(end, months)
		while add_month_ends(end, -months) >= lower:
			end = add_month_ends(end, -months)
		start = add_month_ends(end, -months) + timedelta(days=1)
	else:
		while end < first_day:
			end = add_month_ends(end, months)
		start = first_day
	found = []
	while last_day is None or start <= last_day:
		last = end if last_day is None else min(end, last_day)
		if last > upper:
			break
		if last >= lower:
			found.append((start, last))
		start, end = end + timedelta(days=1), add_month_ends(end, months)
	return found


@dataclass
class Task:
	"""One declaration or payment. party: the company, or the Malta Taxpayer of an income tax task. person: the
	person of a Class 2 payment. first, last: the period. amount: cents payable (negative: a credit or refund), None
	when the app computes none. postponed: a later due date announced by MTCA. done_on, reference, declaration: the
	submission recorded in a Malta Declaration, or the last payment. links: report name and filters of the app report
	that prepares the task, or a document route."""

	kind: str
	party: str
	label: str
	first: date
	last: date
	possible_from: date
	due: date
	company: str = ""
	person: str = ""
	amount: int | None = None
	postponed: date | None = None
	done: bool = False
	done_on: date | None = None
	reference: str = ""
	declaration: str = ""
	note: str = ""
	prepare: dict = field(default_factory=dict)
	pay_key: str = ""

	@property
	def is_payment(self) -> bool:
		return self.kind in PAYMENTS

	@property
	def effective_due(self) -> date:
		return self.postponed if self.postponed and self.postponed > self.due else self.due

	@property
	def key(self) -> str:
		"""Identifies the task across runs: kind, party, person and period."""
		return "|".join((self.kind, self.party, self.person, self.first.isoformat(), self.last.isoformat()))


def status(task: Task, today: date, due_soon_days: int = DEFAULT_DUE_SOON_DAYS) -> str:
	"""The status of a task on a date."""
	if task.done:
		return DONE
	if today < task.possible_from:
		return NOT_YET
	due = task.effective_due
	if today > due:
		return OVERDUE
	if (due - today).days <= due_soon_days:
		return DUE_SOON
	return OPEN


def postponement(postponed: list[tuple[str, date, date]], kind: str, due: date) -> date | None:
	"""The postponed due date of a task from the rows (kind, due date by law, postponed to), or None."""
	later = [to for row_kind, by_law, to in postponed if row_kind == kind and by_law == due and to > due]
	return max(later) if later else None


def select(tasks: list[Task], year: int, list_from: date, show_done: bool) -> list[Task]:
	"""The tasks shown for a calendar year: those due in the year, and those due before it and not done, without
	tasks due before list_from; done tasks only with show_done. Sorted by due date, then kind and party."""
	shown = []
	for task in tasks:
		due = task.effective_due
		if due < list_from or due.year > year:
			continue
		if task.done and (due.year < year or not show_done):
			continue
		shown.append(task)
	shown.sort(key=lambda t: (t.effective_due, KINDS.index(t.kind), t.party, t.person, t.first))
	return shown


def counts(tasks: list[Task], today: date, days: int) -> dict[str, int]:
	"""Number of tasks per status."""
	found = dict.fromkeys(STATUSES, 0)
	for task in tasks:
		found[status(task, today, days)] += 1
	return found


def _escape(text: str) -> str:
	"""A TEXT value of RFC 5545 section 3.3.11."""
	return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fold(line: str) -> list[str]:
	"""A content line folded at 75 octets (RFC 5545 section 3.1)."""
	data = line.encode("utf-8")
	parts, start, width = [], 0, 75
	while start < len(data):
		end = min(start + width, len(data))
		while end < len(data) and (data[end] & 0xC0) == 0x80:
			end -= 1
		parts.append(data[start:end].decode("utf-8"))
		start, width = end, 74
	return [parts[0]] + [" " + part for part in parts[1:]] if parts else [""]


def ics(tasks: list[Task], stamp: str, days: int, describe) -> str:
	"""The calendar file: one all-day event per task on its effective due date, with an alarm `days` days before.
	stamp: the creation time as YYYYMMDDTHHMMSSZ. describe(task) returns the description text."""
	lines = [
		"BEGIN:VCALENDAR",
		"VERSION:2.0",
		"PRODID:-//malta_compliance//Tax Calendar Malta//EN",
		"CALSCALE:GREGORIAN",
		"METHOD:PUBLISH",
	]
	for task in tasks:
		due = task.effective_due
		uid = "".join(ch if ch.isalnum() else "-" for ch in task.key).lower()
		lines += [
			"BEGIN:VEVENT",
			f"UID:{uid}@malta-compliance",
			f"DTSTAMP:{stamp}",
			f"DTSTART;VALUE=DATE:{due.strftime('%Y%m%d')}",
			f"DTEND;VALUE=DATE:{(due + timedelta(days=1)).strftime('%Y%m%d')}",
			f"SUMMARY:{_escape(task.label + ' - ' + (task.person or task.party))}",
			f"DESCRIPTION:{_escape(describe(task))}",
			"TRANSP:TRANSPARENT",
			"BEGIN:VALARM",
			"ACTION:DISPLAY",
			f"DESCRIPTION:{_escape(task.label)}",
			f"TRIGGER:-P{max(days, 0)}D",
			"END:VALARM",
			"END:VEVENT",
		]
	lines.append("END:VCALENDAR")
	return "\r\n".join(folded for line in lines for folded in _fold(line)) + "\r\n"
