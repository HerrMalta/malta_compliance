"""Register of the rules on the place of supply of telecommunications, broadcasting and electronic services and of
intra-Community distance sales of goods to consumers, the place-of-supply threshold, the evidence of the customer's
location, and the Union scheme of the One Stop Shop, each with the period in which it applies and its source
(docs/oss.md). A date outside every version raises NotCovered. REVIEWED_UP_TO is the last calendar year checked
against the sources; later years produce a warning. No Frappe imports.
"""

from dataclasses import dataclass
from datetime import date, timedelta

from malta_compliance.tax.rules import NotCovered

# Last calendar year checked against the sources.
REVIEWED_UP_TO = 2026

MALTA = "MT"
OUTSIDE_EU = "outside the EU"

# Kinds of supply of an item (Item field mc_supply_kind).
SERVICES = "Services"
TBE = "Telecommunications, broadcasting or electronic services"
GOODS = "Goods"
KINDS = (SERVICES, TBE, GOODS)

# Member States other than Malta by ISO 3166 code, with the first and last day on which they belong to the EU for VAT
# purposes; None for open. The United Kingdom applied the EU VAT rules until the end of the transition period.
MEMBER_STATES = {
	**{
		code: (None, None)
		for code in "AT BE BG CY CZ DE DK EE ES FI FR GR HU IE IT LT LU LV NL PL PT RO SE SI SK".split()
	},
	"HR": (date(2013, 7, 1), None),
	"GB": (None, date(2020, 12, 31)),
}
# VAT code of a Member State where it differs from its ISO 3166 code.
VAT_CODE = {"GR": "EL"}

# Who decides the place of supply of a telecommunications, broadcasting or electronic service to a consumer in another
# Member State.
SUPPLIER = "supplier"  # where the supplier is established
CUSTOMER = "customer"  # where the customer is established, has his permanent address or usually resides


@dataclass(frozen=True)
class TbeRule:
	"""Place of supply of telecommunications, broadcasting and electronic services to a non-taxable person for the
	dates first to last; last None means open-ended. consumer_eu: SUPPLIER or CUSTOMER for a consumer in another
	Member State. threshold: the place-of-supply threshold applies."""

	first: date
	last: date | None
	consumer_eu: str
	threshold: bool
	source: str


_THIRD = "VAT Act, Third Schedule, Part Two"
TBE_RULES = (
	TbeRule(
		date(2010, 1, 1),
		date(2014, 12, 31),
		SUPPLIER,
		False,
		f"{_THIRD}, items 2(b) and 11(k) (L.N. 133 of 2009)",
	),
	TbeRule(date(2015, 1, 1), date(2018, 12, 31), CUSTOMER, False, f"{_THIRD}, item 10 (L.N. 133 of 2009 reg. 5)"),
	TbeRule(date(2019, 1, 1), None, CUSTOMER, True, f"{_THIRD}, item 10(1) to (4) (L.N. 297 of 2018)"),
)

# First day of the place-of-supply rule of intra-Community distance sales of goods with the common threshold (Third
# Schedule, Part One, item 4(3)(a) and (5), L.N. 220 of 2020, applied from 1 July 2021). Before it, distance sales
# followed the thresholds of each Member State of arrival, which the app does not cover.
DISTANCE_SALES_FROM = date(2021, 7, 1)
DISTANCE_SALES_SOURCE = "VAT Act, Third Schedule, Part One, item 4(3)(a) and (5) (L.N. 220 of 2020)"


@dataclass(frozen=True)
class Threshold:
	"""The place-of-supply threshold for the dates first to last: the amount in euro that the supplies to consumers in
	other Member States may not exceed in the current and in the preceding calendar year. goods: intra-Community
	distance sales of goods count beside the services. registration_is_option: a registration under the Union scheme
	counts as the option for the place of supply in the customer's Member State."""

	first: date
	last: date | None
	amount: int
	goods: bool
	registration_is_option: bool
	source: str


THRESHOLDS = (
	Threshold(date(2019, 1, 1), date(2021, 6, 30), 10000, False, False, f"{_THIRD}, item 10(2) to (4) (L.N. 297 of 2018)"),
	Threshold(
		date(2021, 7, 1),
		date(2026, 12, 31),
		10000,
		True,
		False,
		f"{_THIRD}, item 10(2) to (4); Part One, item 4(5) (L.N. 220 of 2020)",
	),
	Threshold(
		date(2027, 1, 1),
		None,
		10000,
		True,
		True,
		"Directive 2006/112/EC art. 59c(3) as amended by Directive (EU) 2025/516; Maltese text not yet published "
		"(VAT Act consolidated 2026-10-01)",
	),
)

# The option for the place of supply in the customer's Member State: notice in writing at least this many days before
# the date from which it applies, covering at least this many calendar years (item 10(4); Part One item 4(5)(c)).
OPTION_NOTICE_DAYS = 30
OPTION_YEARS = 2
OPTION_SOURCE = f"{_THIRD}, item 10(4); Part One, item 4(5)(c)"

# Evidence of the customer's location (Council Implementing Regulation (EU) No 282/2011, art. 24b(d) and 24f).
BILLING_ADDRESS = "Billing address"
IP_ADDRESS = "IP address or geolocation"
BANK_DETAILS = "Bank details"
SIM_CODE = "Mobile country code of the SIM card"
LAND_LINE = "Fixed land line"
OTHER_EVIDENCE = "Other commercially relevant information"
EVIDENCE = (BILLING_ADDRESS, IP_ADDRESS, BANK_DETAILS, SIM_CODE, LAND_LINE, OTHER_EVIDENCE)
# Evidence that counts as the single item of the lower rule: points (a) to (e) of art. 24f.
SINGLE_ITEM_EVIDENCE = EVIDENCE[:5]
BY_CUSTOMER = "Customer"
BY_SUPPLIER = "Supplier"
BY_THIRD_PARTY = "Third party"
PROVIDERS = (BY_CUSTOMER, BY_SUPPLIER, BY_THIRD_PARTY)
EVIDENCE_FROM = date(2015, 1, 1)
EVIDENCE_SOURCE = "Council Implementing Regulation (EU) No 282/2011, art. 24b(d) and 24f"


@dataclass(frozen=True)
class EvidenceRule:
	"""Evidence of the customer's location for the dates first to last: the number of non-contradictory items, and the
	amount in euro up to which one item from a third party suffices (None: no such rule)."""

	first: date
	last: date | None
	items: int
	single_item_limit: int | None
	source: str


EVIDENCE_RULES = (
	EvidenceRule(date(2015, 1, 1), date(2018, 12, 31), 2, None, f"{EVIDENCE_SOURCE} (Regulation (EU) No 1042/2013)"),
	EvidenceRule(
		date(2019, 1, 1),
		None,
		2,
		100000,
		f"{EVIDENCE_SOURCE}, second and third paragraphs of art. 24b (Regulation (EU) 2017/2459)",
	),
)


@dataclass(frozen=True)
class Scheme:
	"""The Union scheme for the dates first to last. name: its name in that period. goods: distance sales of goods
	are declared in it. all_services: every service to a consumer taking place in another Member State is declared
	in it, not only telecommunications, broadcasting and electronic services. due_days: the return is due this many
	days after the end of the quarter; None: at the end of the following month. amend_original: corrections amend the
	original return instead of a later one."""

	first: date
	last: date | None
	name: str
	goods: bool
	all_services: bool
	due_days: int | None
	amend_original: bool
	source: str


SCHEMES = (
	Scheme(
		date(2015, 1, 1),
		date(2021, 6, 30),
		"Mini One Stop Shop",
		False,
		False,
		20,
		True,
		"Directive 2006/112/EC art. 369a to 369k as in force from 2015-01-01 (art. 369f: within 20 days); "
		"Regulation (EU) No 282/2011 art. 61",
	),
	Scheme(
		date(2021, 7, 1),
		None,
		"One Stop Shop",
		True,
		True,
		None,
		False,
		"VAT Act, Fourteenth Schedule, Part Seven, Section 3, items 6 to 11 (L.N. 226 of 2020); "
		"Regulation (EU) No 282/2011 art. 61",
	),
)
# Corrections of a return are made within this many years of the date on which it was due (Fourteenth Schedule,
# Part Seven, Section 3, item 7(4); Regulation (EU) No 282/2011 art. 61(2)).
CORRECTION_YEARS = 3
# A registration under the Union scheme applies from the first day of the quarter following the notice, or from the
# first supply when notified by the tenth day of the following month (Regulation (EU) No 282/2011 art. 57d(1)).
NOTICE_DAY = 10


def _in(version, on: date) -> bool:
	return version.first <= on and (version.last is None or on <= version.last)


def _find(versions, on: date, what: str):
	for version in versions:
		if _in(version, on):
			return version
	raise NotCovered(f"No rule on {what} covers {on.isoformat()}")


def is_member_state(code: str, on: date) -> bool:
	"""Whether the country with the ISO code is a Member State other than Malta on the date."""
	if code not in MEMBER_STATES:
		return False
	first, last = MEMBER_STATES[code]
	return (first is None or first <= on) and (last is None or on <= last)


def vat_code(code: str) -> str:
	"""The VAT code of a Member State (EL for Greece), from its ISO code."""
	return VAT_CODE.get(code, code)


def tbe_rule(on: date) -> TbeRule:
	return _find(TBE_RULES, on, "the place of supply of electronic services")


def threshold(on: date) -> Threshold | None:
	"""The place-of-supply threshold in force on the date, None before it."""
	for version in THRESHOLDS:
		if _in(version, on):
			return version
	return None


def evidence_rule(on: date) -> EvidenceRule | None:
	"""The evidence rule in force on the date, None before it."""
	for version in EVIDENCE_RULES:
		if _in(version, on):
			return version
	return None


def scheme(on: date) -> Scheme:
	return _find(SCHEMES, on, "the Union scheme")


def quarter(on: date) -> tuple[int, int]:
	"""(year, quarter) of a date."""
	return on.year, (on.month - 1) // 3 + 1


def quarter_bounds(year: int, number: int) -> tuple[date, date]:
	"""First and last day of a calendar quarter."""
	first = date(year, 3 * number - 2, 1)
	following = date(year + 1, 1, 1) if number == 4 else date(year, 3 * number + 1, 1)
	return first, following - timedelta(days=1)


def quarter_label(year: int, number: int) -> str:
	"""The quarter as in the return, such as "Q3.2026"."""
	return f"Q{number}.{year}"


def due_date(year: int, number: int) -> date:
	"""Due date of the return and of the payment of a quarter."""
	last = quarter_bounds(year, number)[1]
	version = scheme(last)
	if version.due_days is not None:
		return last + timedelta(days=version.due_days)
	return month_end(last + timedelta(days=1))


def month_end(on: date) -> date:
	"""The last day of the month of a date."""
	following = date(on.year + 1, 1, 1) if on.month == 12 else date(on.year, on.month + 1, 1)
	return following - timedelta(days=1)


def correction_deadline(year: int, number: int) -> date:
	"""Last day on which a return of the quarter can be corrected through the scheme."""
	due = due_date(year, number)
	try:
		return due.replace(year=due.year + CORRECTION_YEARS)
	except ValueError:
		return due.replace(year=due.year + CORRECTION_YEARS, day=28)


def option_earliest(notified: date) -> date:
	"""The earliest day from which an option notified on the date can apply."""
	return notified + timedelta(days=OPTION_NOTICE_DAYS)


def option_last_binding_day(first: date) -> date:
	"""The last day up to which an option applying from the date binds the supplier."""
	return date(first.year + OPTION_YEARS - 1, 12, 31)


def review_warning(year: int) -> str | None:
	"""Warning text when the year lies after the last reviewed year, else None."""
	if year > REVIEWED_UP_TO:
		return (
			f"The rules on the place of supply to consumers in other Member States and on the One Stop Shop of this app "
			f"were reviewed up to {REVIEWED_UP_TO}; {year} is not yet covered by a review."
		)
	return None
