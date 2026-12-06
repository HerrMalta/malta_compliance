"""The recapitulative statement of a period (docs/recapitulative-statement.md): one line per Member State, triangular
trade and VAT identification number of the customer with the total value of the goods and of the services, the
call-off stock of the period, the check of the quarterly submission against the threshold of goods, and the upload
files of the MTCA portal (pipe-delimited and XML). Amounts in cents of a euro. No Frappe imports.
"""

import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from xml.sax.saxutils import escape

from malta_compliance.vat import oss_rules, recap_rules
from malta_compliance.vat.rules import LatePenalty


@dataclass(frozen=True)
class Supply:
	"""A sale or a transfer of own goods. vat_number: normalized, with its prefix; empty when unknown. goods and
	services: net values in cents, negative for a credit note. category: tax category of an invoice, None for an
	entry of the record "Malta Recapitulative Entry". triangular: the goods are a supply of an intermediate party
	in a triangular transaction."""

	voucher_type: str
	name: str
	posting_date: date
	vat_number: str
	party: str
	goods: int
	services: int
	category: str | None = None
	triangular: bool = False


@dataclass(frozen=True)
class CallOff:
	"""Goods dispatched under call-off stock arrangements, or a change of the customer they are intended for."""

	name: str
	posting_date: date
	vat_number: str
	party: str
	replaced: str = ""


@dataclass
class Line:
	"""A line of the statement. code: prefix of the VAT number (the Member State); vat_number: with the prefix."""

	code: str
	triangular: bool
	vat_number: str
	name: str = ""
	goods: int = 0
	services: int = 0
	supplies: list[Supply] = field(default_factory=list)
	problems: list[str] = field(default_factory=list)

	@property
	def number(self) -> str:
		"""The VAT number as the portal shows it, without the prefix."""
		return self.vat_number[len(self.code) :] if self.code else self.vat_number

	@property
	def country(self) -> str:
		return recap_rules.country_name(self.code) if self.code else ""

	@property
	def in_file(self) -> bool:
		return not self.problems


@dataclass(frozen=True)
class Basis:
	"""Whether a quarterly statement is allowed for a quarter. exceeded: (label, cents) of the quarter or month in
	which the goods exceed the threshold; months_due: for a threshold exceeded within the quarter, the last month
	whose statement is due on the date given."""

	allowed: bool
	threshold: int
	exceeded: tuple[str, int] | None = None
	months_due: tuple[str, date] | None = None


@dataclass
class Statement:
	first: date
	last: date
	quarterly: bool
	rule: recap_rules.StatementRule
	due: date
	penalty: LatePenalty
	lines: list[Line] = field(default_factory=list)
	cancelled: list[Line] = field(default_factory=list)
	call_offs: list[CallOff] = field(default_factory=list)
	not_counted: list[Supply] = field(default_factory=list)
	basis: Basis | None = None

	@property
	def file_lines(self) -> list[Line]:
		return [line for line in self.lines if line.in_file]

	@property
	def goods(self) -> int:
		return sum(line.goods for line in self.file_lines)

	@property
	def services(self) -> int:
		return sum(line.services for line in self.file_lines)


def categories_on(on: date) -> tuple[str, ...]:
	"""The categories listed on the date; before the first rule those of the first rule (for the threshold)."""
	first = recap_rules.STATEMENT_RULES[0]
	return recap_rules.statement_rule(max(on, first.first)).categories


def counted(supply: Supply) -> bool:
	"""Whether the statement lists the supply: an entry, a triangular supply, or a sale of a category listed on its
	date."""
	return supply.category is None or supply.triangular or supply.category in categories_on(supply.posting_date)


def line_problems(line: Line) -> list[str]:
	problems = []
	if not line.vat_number:
		return ["No VAT identification number of the customer."]
	if not line.code:
		problems.append(f"The VAT number {line.vat_number} has no country prefix.")
	else:
		outside = sorted(
			{s.posting_date for s in line.supplies if not recap_rules.is_member_state(line.code, s.posting_date)}
		)
		if outside:
			problems.append(
				f"{line.code} is not the prefix of a Member State other than Malta on {outside[0].isoformat()}."
			)
		if line.code == recap_rules.NORTHERN_IRELAND and line.services:
			problems.append("Services to Northern Ireland (XI) are supplied outside the EU; XI applies to goods only.")
	if len(line.vat_number) > recap_rules.MAX_VAT_NUMBER:
		problems.append(f"The VAT number has more than {recap_rules.MAX_VAT_NUMBER} characters with its prefix.")
	if line.goods < 0 or line.services < 0:
		problems.append(
			"Credit notes exceed the supplies of the period; the portal accepts no negative values, so the statement "
			"of the period of the supply is corrected."
		)
	return problems


def group(supplies: list[Supply]) -> list[Line]:
	"""Lines by prefix, triangular trade and VAT number. The goods of a triangular supply form their own line; its
	services, if any, join the customer's other line. The name is that of the latest supply."""
	lines: dict[tuple, Line] = {}
	order = sorted(supplies, key=lambda s: (s.posting_date, s.name))
	for supply in order:
		code = recap_rules.prefix(supply.vat_number)
		parts = []
		if supply.triangular and supply.goods:
			parts.append((True, supply.goods, 0))
			if supply.services:
				parts.append((False, 0, supply.services))
		else:
			parts.append((False, supply.goods, supply.services))
		for triangular, goods, services in parts:
			# Supplies without a VAT number stay apart per customer.
			key = (code, triangular, supply.vat_number or f"\0{supply.party}")
			line = lines.get(key)
			if line is None:
				line = lines[key] = Line(code, triangular, supply.vat_number)
			line.goods += goods
			line.services += services
			line.name = supply.party
			line.supplies.append(supply)
	return sorted(lines.values(), key=lambda line: (line.vat_number or "~", line.triangular, line.name))


def goods_threshold_check(supplies: list[Supply], first: date, threshold: int) -> Basis:
	"""Whether the quarter starting on first may be declared quarterly (S.L. 406.14 reg. 3(2)): the goods of the
	quarter and of each of the four preceding quarters do not exceed the threshold (euro). Goods exceeding it
	within the quarter end the option after that month."""
	limit = threshold * 100
	year, number = oss_rules.quarter(first)
	by_quarter = defaultdict(int)
	by_month = defaultdict(int)
	for supply in supplies:
		if supply.goods:
			by_quarter[oss_rules.quarter(supply.posting_date)] += supply.goods
			by_month[(supply.posting_date.year, supply.posting_date.month)] += supply.goods
	for back in range(4, 0, -1):
		index = (year * 4 + number - 1) - back
		key = (index // 4, index % 4 + 1)
		if by_quarter[key] > limit:
			return Basis(False, threshold, (oss_rules.quarter_label(*key), by_quarter[key]))
	running = 0
	for month in range(first.month, first.month + 3):
		running += by_month[(year, month)]
		if running > limit:
			label = f"{recap_rules.MONTHS[month - 1]} {year}"
			last_of_month = recap_rules.period_bounds(year, recap_rules.MONTHS[month - 1])[1]
			return Basis(False, threshold, (label, running), (label, recap_rules.due_date(last_of_month)))
	return Basis(True, threshold)


def compute(supplies: list[Supply], call_offs: list[CallOff], first: date, last: date, quarterly: bool) -> Statement:
	"""The statement of the period first to last from the supplies of the period and, for a quarter, of the four
	quarters before it (for the threshold of goods)."""
	rule = recap_rules.statement_rule(last)
	due = recap_rules.due_date(last)
	result = Statement(first, last, quarterly, rule, due, recap_rules.late_statement(due))
	of_period = [s for s in supplies if first <= s.posting_date <= last]
	result.not_counted = [s for s in of_period if not counted(s)]
	lines = group([s for s in of_period if counted(s)])
	for line in lines:
		line.problems = line_problems(line)
		if line.in_file and not line.goods and not line.services:
			result.cancelled.append(line)
		else:
			result.lines.append(line)
	result.call_offs = sorted(
		(c for c in call_offs if first <= c.posting_date <= last), key=lambda c: (c.posting_date, c.name)
	)
	if quarterly:
		result.basis = goods_threshold_check([s for s in supplies if counted(s)], first, rule.goods_threshold)
	return result


def amount(cents: int) -> str:
	"""A non-negative amount in cents as the upload files hold it: digits, a point and two decimals."""
	return f"{cents // 100}.{cents % 100:02d}"


# Letters without a decomposition into a base letter and a mark.
_LETTERS = {"ß": "SS", "Æ": "AE", "Œ": "OE", "Ø": "O", "Ł": "L", "Đ": "D", "Ð": "D", "Þ": "TH", "Ħ": "H", "ı": "I"}


def file_name(name: str) -> str:
	"""A name for the upload files: capital letters of the basic Latin alphabet, at most 60 characters."""
	text = name.upper()
	for letter, plain in _LETTERS.items():
		text = text.replace(letter, plain).replace(letter.lower(), plain)
	text = unicodedata.normalize("NFKD", text)
	text = "".join(char for char in text if not unicodedata.combining(char))
	text = text.encode("ascii", "ignore").decode("ascii").replace("|", " ")
	text = " ".join(text.split())
	return text[: recap_rules.MAX_NAME].rstrip()


def pipe_file(statement: Statement) -> str:
	"""The pipe-delimited upload file: triangular trade (0/1), VAT number with prefix, name, goods, services; lines
	ended by CRLF."""
	return "".join(
		f"{int(line.triangular)}|{line.vat_number}|{file_name(line.name)}|{amount(line.goods)}|{amount(line.services)}\r\n"
		for line in statement.file_lines
	)


def xml_file(statement: Statement) -> str:
	"""The XML upload file of the example in MTCA's guidelines."""
	parts = [
		'<?xml version="1.0" encoding="UTF-8"?>\r\n',
		'<erecap xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:noNamespaceSchemaLocation="erecap.xsd">\r\n',
	]
	for line in statement.file_lines:
		parts += [
			"  <application>\r\n",
			f"    <triangulartrade>{int(line.triangular)}</triangulartrade>\r\n",
			f"    <customervatno>{escape(line.vat_number)}</customervatno>\r\n",
			f"    <customername>{escape(file_name(line.name))}</customername>\r\n",
			f"    <totalgoods>{amount(line.goods)}</totalgoods>\r\n",
			f"    <totalservices>{amount(line.services)}</totalservices>\r\n",
			"  </application>\r\n",
		]
	parts.append("</erecap>\r\n")
	return "".join(parts)


def money(cents: int) -> str:
	sign = "-" if cents < 0 else ""
	cents = abs(cents)
	return f"{sign}{cents // 100:,}.{cents % 100:02d}"
