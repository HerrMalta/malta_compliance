"""Register of the rules on the recapitulative statement of intra-Community supplies (VAT Act art. 30(2); S.L. 406.14),
each with the period in which it applies and its source (docs/recapitulative-statement.md): who submits it, the tax
categories whose sales it lists, the periods of submission with the threshold of goods for a quarterly statement, the
due date, the penalty for a late statement and the Member States by the prefix of a VAT identification number. A date
outside every version raises NotCovered. REVIEWED_UP_TO is the last calendar year checked against the sources; later
years produce a warning. No Frappe imports.
"""

import calendar
from dataclasses import dataclass
from datetime import date

from malta_compliance.tax.rules import NotCovered
from malta_compliance.vat import oss_rules
from malta_compliance.vat.categories import ARTICLE_11
from malta_compliance.vat.rules import LatePenalty

# Last calendar year checked against the sources.
REVIEWED_UP_TO = 2026

# Sales of an Article 10 registration listed in the statement: exempt intra-Community supplies of goods and services
# whose VAT the customer in another Member State pays.
ARTICLE_10_CATEGORY = "VAT Box 1 EU business customer liable"
# Services of an Article 11 registration whose VAT the customer in another Member State pays.
ARTICLE_11_CATEGORIES = tuple(category.title for category in ARTICLE_11 if category.eu_customer)

# Registrations of the record "Malta VAT Registration" (vat/registration.py).
ARTICLE_10 = "Article 10"
ARTICLE_11 = "Article 11"
ARTICLE_12 = "Article 12"


@dataclass(frozen=True)
class StatementRule:
	"""Who submits the statement and which sales it lists, for the dates first to last; last None means open-ended.
	registrations: the registrations whose holder submits it. categories: the tax categories of the sales listed.
	goods_threshold: euro of goods per calendar quarter up to which a quarterly statement is allowed."""

	first: date
	last: date | None
	registrations: tuple[str, ...]
	categories: tuple[str, ...]
	goods_threshold: int
	source: str


STATEMENT_RULES = (
	StatementRule(
		date(2010, 1, 1),
		date(2024, 12, 31),
		(ARTICLE_10, ARTICLE_11, ARTICLE_12),
		(ARTICLE_10_CATEGORY, *ARTICLE_11_CATEGORIES),
		50000,
		"VAT Act art. 30(3) as in force until 2024 (Act II of 2009); S.L. 406.14 reg. 3 and 4 (L.N. 363 of 2009)",
	),
	StatementRule(
		date(2025, 1, 1),
		None,
		(ARTICLE_10,),
		(ARTICLE_10_CATEGORY,),
		50000,
		"VAT Act art. 30(2) (Act XXXVIII of 2024); S.L. 406.14 reg. 3 and 4 (L.N. 352 of 2024)",
	),
)

# Penalty for a statement furnished late, keyed to its due date (VAT Act art. 38(2)).
LATE_STATEMENT = (
	LatePenalty(date(2010, 1, 1), date(2023, 4, 3), 10, 120, "VAT Act art. 38(2) (Act II of 2009, art. 43)"),
	LatePenalty(date(2023, 4, 4), None, 50, 600, "VAT Act art. 38(2)(b) (Act XII of 2023, art. 58)"),
)

# First day of the call-off stock arrangements (S.L. 406.14 reg. 3(4), L.N. 249 of 2019).
CALL_OFF_FROM = date(2020, 1, 1)

# Day of the month following the period by which the statement is submitted (S.L. 406.14 reg. 3).
DUE_DAY = 15

# Periods of the report: the calendar quarters, then the calendar months.
QUARTERS = ("Q1", "Q2", "Q3", "Q4")
MONTHS = tuple(calendar.month_name[number] for number in range(1, 13))
PERIODS = QUARTERS + MONTHS

# Member States by the prefix of a VAT identification number, with the country name of the MTCA portal.
COUNTRY_NAMES = {
	"AT": "Austria",
	"BE": "Belgium",
	"BG": "Bulgaria",
	"CY": "Cyprus",
	"CZ": "Czech Republic",
	"DE": "Germany",
	"DK": "Denmark",
	"EE": "Estonia",
	"EL": "Greece",
	"ES": "Spain",
	"FI": "Finland",
	"FR": "France",
	"GB": "United Kingdom",
	"HR": "Croatia",
	"HU": "Hungary",
	"IE": "Ireland",
	"IT": "Italy",
	"LT": "Lithuania",
	"LU": "Luxembourg",
	"LV": "Latvia",
	"NL": "Netherlands",
	"PL": "Poland",
	"PT": "Portugal",
	"RO": "Romania",
	"SE": "Sweden",
	"SI": "Slovenia",
	"SK": "Slovakia",
	"XI": "Northern Ireland",
}
# ISO 3166 code of a VAT prefix where they differ.
ISO_CODE = {"EL": "GR"}
# Northern Ireland: goods only, from the end of the transition period (Withdrawal Agreement, Protocol on
# Ireland/Northern Ireland, art. 8; now the Windsor Framework).
NORTHERN_IRELAND = "XI"
NORTHERN_IRELAND_FROM = date(2021, 1, 1)
# Longest VAT identification number with its prefix accepted by the portal (MTCA, file upload guidelines).
MAX_VAT_NUMBER = 14
# Longest name accepted by the portal.
MAX_NAME = 60


def _in(version, on: date) -> bool:
	return version.first <= on and (version.last is None or on <= version.last)


def statement_rule(on: date) -> StatementRule:
	for version in STATEMENT_RULES:
		if _in(version, on):
			return version
	raise NotCovered(f"No rule on the recapitulative statement covers {on.isoformat()}")


def late_statement(due: date) -> LatePenalty:
	"""The penalty for a statement due on the date and furnished late."""
	for version in LATE_STATEMENT:
		if _in(version, due):
			return version
	raise NotCovered(f"No penalty for a late recapitulative statement covers {due.isoformat()}")


def period_bounds(year: int, period: str) -> tuple[date, date, bool]:
	"""First and last day of a period of the report and whether it is a calendar quarter."""
	if period in QUARTERS:
		number = QUARTERS.index(period) + 1
		first, last = oss_rules.quarter_bounds(year, number)
		return first, last, True
	if period in MONTHS:
		month = MONTHS.index(period) + 1
		return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1]), False
	raise ValueError(f"Period {period} is none of {', '.join(PERIODS)}")


def period_label(year: int, period: str) -> str:
	"""The period as on the MTCA portal, such as "July - September (Quarter 3) 2026" or "March 2026"."""
	first, last, quarterly = period_bounds(year, period)
	if quarterly:
		return f"{MONTHS[first.month - 1]} - {MONTHS[last.month - 1]} (Quarter {QUARTERS.index(period) + 1}) {year}"
	return f"{period} {year}"


def due_date(last: date) -> date:
	"""Due date of the statement of a period ending on the date: the 15th day of the following month."""
	if last.month == 12:
		return date(last.year + 1, 1, DUE_DAY)
	return date(last.year, last.month + 1, DUE_DAY)


def normalize(vat_number: str | None) -> str:
	"""A VAT identification number without spaces, dots, dashes and slashes, in capitals."""
	text = (vat_number or "").upper()
	for char in " .-/\t":
		text = text.replace(char, "")
	return text


def prefix(vat_number: str) -> str:
	"""The prefix of two letters of a normalized VAT identification number, empty without one."""
	head = vat_number[:2]
	return head if len(head) == 2 and head.isalpha() else ""


def is_member_state(code: str, on: date) -> bool:
	"""Whether the VAT prefix names a Member State other than Malta on the date; XI from 2021 for goods. GR is no
	VAT prefix (Greece uses EL)."""
	if code not in COUNTRY_NAMES:
		return False
	if code == NORTHERN_IRELAND:
		return on >= NORTHERN_IRELAND_FROM
	return oss_rules.is_member_state(ISO_CODE.get(code, code), on)


def country_name(code: str) -> str:
	return COUNTRY_NAMES.get(code, code)


def review_warning(year: int) -> str | None:
	"""Warning text when the year lies after the last reviewed year, else None."""
	if year > REVIEWED_UP_TO:
		return (
			f"The rules on the recapitulative statement of this app were reviewed up to {REVIEWED_UP_TO}; {year} is "
			"not yet covered by a review."
		)
	return None
