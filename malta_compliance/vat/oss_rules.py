"""Register of the rules on the place of supply of goods and services (VAT Act, Third Schedule, Parts One and Two),
the place-of-supply threshold with the options, the evidence of the customer's location, and the Union scheme of
the One Stop Shop, each with the period in which it applies and its source (docs/place-of-supply.md, docs/oss.md).
A date outside every version raises NotCovered. REVIEWED_UP_TO is the last calendar year checked against the
sources; later years produce a warning. No Frappe imports.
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
		f"{_THIRD}, items 2(2) and 11(i) to (k) (L.N. 133 of 2009)",
	),
	TbeRule(
		date(2015, 1, 1), date(2018, 12, 31), CUSTOMER, False, f"{_THIRD}, item 10 (L.N. 133 of 2009 reg. 5)"
	),
	TbeRule(
		date(2019, 1, 1),
		date(2021, 6, 30),
		CUSTOMER,
		True,
		f"{_THIRD}, item 10(1) to (4) (L.N. 297 of 2018)",
	),
	TbeRule(date(2021, 7, 1), None, CUSTOMER, True, f"{_THIRD}, item 10(1) to (4) (L.N. 220 of 2020)"),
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
	Threshold(
		date(2019, 1, 1),
		date(2021, 6, 30),
		10000,
		False,
		False,
		f"{_THIRD}, item 10(2) to (4) (L.N. 297 of 2018)",
	),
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
# An option notified before this date covers distance sales of goods and the services of item 10 for its whole period
# (L.N. 220 of 2020); an option notified from it covers its own kind (Act IX of 2025 art. 73, applied from its
# publication in the Gazette; docs/place-of-supply.md, "Readings", I.2).
SEPARATE_OPTIONS_FROM = date(2025, 4, 17)
SEPARATE_OPTIONS_SOURCE = (
	"VAT Act, Third Schedule, Part One, item 4(5)(c); Part Two, item 10(4) (Act IX of 2025 art. 73)"
)

# First day of the Third Schedule as substituted by L.N. 133 of 2009 (reg. 2); no place of supply is decided before.
RULES_FROM = date(2010, 1, 1)
_FIRST = "VAT Act, Third Schedule, Part One"
_N133 = "L.N. 133 of 2009"
_N220 = "L.N. 220 of 2020"
_N344 = "L.N. 344 of 2024"
_UNTIL_C220 = date(2021, 6, 30)

# Rules of Part Two for a service other than a telecommunications, broadcasting or electronic service (field
# mc_service_rule of Item and Sales Invoice Item). Empty means GENERAL_RULE.
GENERAL_RULE = "General rule"
INTERMEDIARY = "Intermediary acting in the name and on behalf of another person"
IMMOVABLE = "Connected with immovable property"
PASSENGERS = "Passenger transport within one country"
PASSENGERS_ACROSS = "Passenger transport through several countries"
GOODS_TRANSPORT = "Transport of goods within one country"
GOODS_TRANSPORT_ACROSS = "Transport of goods through several countries, not intra-Community"
INTRA_TRANSPORT = "Intra-Community transport of goods"
ADMISSION = "Admission to an event"
ACTIVITY = "Cultural, artistic, sporting, scientific, educational, entertainment or similar activity"
ANCILLARY_TRANSPORT = "Ancillary transport activity"
MOVABLE_WORK = "Valuation of or work on movable goods"
RESTAURANT = "Restaurant or catering"
ON_BOARD = "Restaurant or catering on board during passenger transport"
SHORT_HIRE = "Short-term hire of a means of transport"
LONG_HIRE = "Long-term hire of a means of transport"
BOAT_HIRE = "Long-term hire of a pleasure boat"
RIGHTS = "Transfer of copyrights, patents, licences, trade marks or similar rights"
ADVERTISING = "Advertising"
CONSULTANCY = "Consultancy, engineering, legal, accounting, data processing or information"
REFRAIN = "Obligation to refrain from a business activity or right"
FINANCE = "Banking, financial or insurance transaction"
STAFF = "Supply of staff"
MOVABLE_HIRE = "Hire of movable goods other than means of transport"
NETWORK_ACCESS = "Access to or transmission through gas, electricity, heating or cooling networks"
# The services of Part Two, item 11 by their letter.
ITEM_11 = {
	RIGHTS: "a",
	ADVERTISING: "b",
	CONSULTANCY: "c",
	REFRAIN: "d",
	FINANCE: "e",
	STAFF: "f",
	MOVABLE_HIRE: "g",
	NETWORK_ACCESS: "h",
}
SERVICE_RULES = (
	GENERAL_RULE,
	INTERMEDIARY,
	IMMOVABLE,
	PASSENGERS,
	PASSENGERS_ACROSS,
	GOODS_TRANSPORT,
	GOODS_TRANSPORT_ACROSS,
	INTRA_TRANSPORT,
	ADMISSION,
	ACTIVITY,
	ANCILLARY_TRANSPORT,
	MOVABLE_WORK,
	RESTAURANT,
	ON_BOARD,
	SHORT_HIRE,
	LONG_HIRE,
	BOAT_HIRE,
	*ITEM_11,
)
# Rules whose place is a country named on the sale (Sales Invoice field mc_place_country): where the property lies,
# the transport, event or work takes place, the means of transport is put at the customer's disposal, the passenger
# transport departs, or the underlying transaction of the intermediary takes place.
AT_PLACE = (
	INTERMEDIARY,
	IMMOVABLE,
	PASSENGERS,
	GOODS_TRANSPORT,
	INTRA_TRANSPORT,
	ADMISSION,
	ACTIVITY,
	ANCILLARY_TRANSPORT,
	MOVABLE_WORK,
	RESTAURANT,
	ON_BOARD,
	SHORT_HIRE,
	BOAT_HIRE,
)

# Goods for which a rule other than items 1 and 4 of Part One decides, or which item 4 leaves out (field
# mc_special_goods of Item and Sales Invoice Item).
NEW_MEANS = "New means of transport"
EXCISE = "Excise goods"
MARGIN = "Second-hand goods, works of art, collectors' items or antiques under the margin scheme"
ON_BOARD_GOODS = "Supplied on board a ship, aircraft or train during passenger transport"
NETWORK = "Gas, electricity, heat or cooling through a network"
SPECIAL_GOODS = (NEW_MEANS, EXCISE, MARGIN, ON_BOARD_GOODS, NETWORK)

# Exemptions of the Fifth Schedule (field mc_exemption): Part One with credit, Part Two without credit.
WITH_CREDIT = "Exempt with credit"
WITHOUT_CREDIT = "Exempt without credit"
EXEMPTIONS = (WITH_CREDIT, WITHOUT_CREDIT)
EXEMPTION_PART = {WITH_CREDIT: "Part One", WITHOUT_CREDIT: "Part Two"}

# Keys of the provisions in SOURCES.
GOODS_AT_HANDOVER = "goods not transported"
GOODS_TRANSPORTED = "goods transported"
GOODS_CHAIN = "chain of supplies"
GOODS_IMPORTED = "goods imported"
GOODS_INSTALLED = "goods installed"
GOODS_ON_BOARD = "goods on board"
DISTANCE_SALE = "distance sale"
DISTANCE_MARGIN = "distance sale of margin goods"
GOODS_NETWORK = "goods through a network"
SERVICE_BUSINESS = "service to a taxable person"
SERVICE_CONSUMER = "service to a non-taxable person"
EVENT_BUSINESS = "admission of a taxable person"
EVENT_CONSUMER = "activity for a non-taxable person"
EVENT_STREAMED = "streamed activity for a non-taxable person"
ANCILLARY_CONSUMER = "ancillary transport activity for a non-taxable person"
WORK_CONSUMER = "work on movable goods for a non-taxable person"
HIRE_CONSUMER = "long-term hire for a non-taxable person"
BOAT_CONSUMER = "long-term hire of a pleasure boat for a non-taxable person"
EXPORT_BY_SELLER = "export by the seller"
EXPORT_BY_PURCHASER = "export by the purchaser"
INTRA_SUPPLY = "intra-Community supply"
INTRA_NEW_MEANS = "intra-Community supply of new means of transport"


def _always(text: str) -> tuple:
	return ((RULES_FROM, None, text),)


# Per key the versions (first day, last day or None, source). Unchanged wording since 2010 has one version.
SOURCES = {
	GOODS_AT_HANDOVER: _always(f"{_FIRST}, item 1(a)"),
	GOODS_TRANSPORTED: _always(f"{_FIRST}, item 1(b)"),
	GOODS_CHAIN: (
		(RULES_FROM, date(2019, 12, 31), f"{_FIRST}, item 1(b) ({_N133}); no rule on chains of supplies"),
		(date(2020, 1, 1), _UNTIL_C220, f"{_FIRST}, item 1(d) (L.N. 250 of 2019)"),
		(DISTANCE_SALES_FROM, None, f"{_FIRST}, item 1(b), provisos ({_N220})"),
	),
	GOODS_IMPORTED: _always(f"{_FIRST}, item 1(c)"),
	GOODS_INSTALLED: _always(f"{_FIRST}, item 2"),
	GOODS_ON_BOARD: _always(f"{_FIRST}, item 3"),
	DISTANCE_SALE: (
		(RULES_FROM, _UNTIL_C220, f"{_FIRST}, item 4(2) ({_N133})"),
		(DISTANCE_SALES_FROM, None, DISTANCE_SALES_SOURCE),
	),
	DISTANCE_MARGIN: (
		(RULES_FROM, _UNTIL_C220, f"{_FIRST}, items 1(b) and 4(1)(a)(iii) ({_N133})"),
		(DISTANCE_SALES_FROM, None, f"{_FIRST}, items 1(b) and 4(4) ({_N220})"),
	),
	GOODS_NETWORK: (
		(RULES_FROM, date(2010, 12, 31), f"{_FIRST}, item 1 ({_N133}); no rule on networks"),
		(date(2011, 1, 1), None, f"{_FIRST}, item 5 (L.N. 533 of 2010)"),
	),
	SERVICE_BUSINESS: (
		(RULES_FROM, _UNTIL_C220, f"{_THIRD}, item 2(1) ({_N133})"),
		(DISTANCE_SALES_FROM, None, f"{_THIRD}, item 2(a) ({_N220})"),
	),
	SERVICE_CONSUMER: (
		(RULES_FROM, _UNTIL_C220, f"{_THIRD}, item 2(2) ({_N133})"),
		(DISTANCE_SALES_FROM, None, f"{_THIRD}, item 2(b) ({_N220})"),
	),
	INTERMEDIARY: _always(f"{_THIRD}, item 3"),
	IMMOVABLE: _always(f"{_THIRD}, item 4"),
	PASSENGERS: _always(f"{_THIRD}, item 5(1)"),
	PASSENGERS_ACROSS: _always(f"{_THIRD}, item 5(1)"),
	GOODS_TRANSPORT: _always(f"{_THIRD}, item 5(2)"),
	GOODS_TRANSPORT_ACROSS: _always(f"{_THIRD}, item 5(2)"),
	INTRA_TRANSPORT: _always(f"{_THIRD}, item 5(3)"),
	EVENT_BUSINESS: (
		(RULES_FROM, date(2010, 12, 31), f"{_THIRD}, item 6(1) ({_N133})"),
		(date(2011, 1, 1), date(2024, 12, 31), f"{_THIRD}, item 6(1) ({_N133} reg. 3)"),
		(date(2025, 1, 1), None, f"{_THIRD}, item 6(1) ({_N344})"),
	),
	EVENT_CONSUMER: (
		(RULES_FROM, date(2010, 12, 31), f"{_THIRD}, item 6(1) ({_N133})"),
		(date(2011, 1, 1), date(2024, 12, 31), f"{_THIRD}, item 6(2)(a) ({_N133} reg. 3)"),
		(date(2025, 1, 1), None, f"{_THIRD}, item 6(2)(a) ({_N344})"),
	),
	EVENT_STREAMED: ((date(2025, 1, 1), None, f"{_THIRD}, item 6(2)(a), proviso ({_N344})"),),
	ANCILLARY_CONSUMER: (
		(RULES_FROM, date(2010, 12, 31), f"{_THIRD}, item 6(2)(a) ({_N133})"),
		(date(2011, 1, 1), date(2024, 12, 31), f"{_THIRD}, item 6(2)(b)(i) ({_N133} reg. 3)"),
		(date(2025, 1, 1), None, f"{_THIRD}, item 6(2)(b)(i) ({_N344})"),
	),
	WORK_CONSUMER: (
		(RULES_FROM, date(2010, 12, 31), f"{_THIRD}, item 6(2)(b) ({_N133})"),
		(date(2011, 1, 1), date(2024, 12, 31), f"{_THIRD}, item 6(2)(b)(ii) ({_N133} reg. 3)"),
		(date(2025, 1, 1), None, f"{_THIRD}, item 6(2)(b)(ii) ({_N344})"),
	),
	RESTAURANT: _always(f"{_THIRD}, item 7"),
	ON_BOARD: _always(f"{_THIRD}, item 9"),
	SHORT_HIRE: _always(f"{_THIRD}, item 8(1)"),
	HIRE_CONSUMER: ((date(2013, 1, 1), None, f"{_THIRD}, item 8(2) ({_N133} reg. 4)"),),
	BOAT_CONSUMER: ((date(2013, 1, 1), None, f"{_THIRD}, item 8(2), second paragraph ({_N133} reg. 4)"),),
	**{
		rule: _always(f"{_THIRD}, item 11({letter})")
		for rule, letter in ITEM_11.items()
		if rule != NETWORK_ACCESS
	},
	NETWORK_ACCESS: (
		(RULES_FROM, date(2010, 12, 31), f"{_THIRD}, item 11(h) ({_N133})"),
		(date(2011, 1, 1), None, f"{_THIRD}, item 11(h) (L.N. 533 of 2010)"),
	),
	EXPORT_BY_SELLER: _always("VAT Act, Fifth Schedule, Part One, item 1(1)"),
	EXPORT_BY_PURCHASER: _always("VAT Act, Fifth Schedule, Part One, item 1(2)"),
	INTRA_SUPPLY: _always("VAT Act, Fifth Schedule, Part One, item 3(1)"),
	INTRA_NEW_MEANS: _always("VAT Act, Fifth Schedule, Part One, item 3(2)"),
}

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
	EvidenceRule(
		date(2015, 1, 1), date(2018, 12, 31), 2, None, f"{EVIDENCE_SOURCE} (Regulation (EU) No 1042/2013)"
	),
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


def vat_number_state(number: str | None) -> str:
	"""The ISO code of the Member State (Malta included) that issued a VAT identification number, by its prefix; ""
	for another prefix."""
	prefix = (number or "").strip().upper()[:2]
	code = {vat: iso for iso, vat in VAT_CODE.items()}.get(prefix, prefix)
	return code if code in MEMBER_STATES or code == MALTA else ""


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


def scheme_covers(kind: str, on: date) -> bool:
	"""Whether the Union scheme in force on the date declares supplies of the kind to consumers; False before it."""
	try:
		version = scheme(on)
	except NotCovered:
		return False
	if kind == GOODS:
		return version.goods
	if kind == SERVICES:
		return version.all_services
	return True


def source(key: str, on: date) -> str:
	"""The source of the provision of SOURCES in force on the date; raises NotCovered outside its versions."""
	for first, last, text in SOURCES[key]:
		if first <= on and (last is None or on <= last):
			return text
	raise NotCovered(f"No rule on the {key} covers {on.isoformat()}")


def joint_option(first: date, notified: date | None = None) -> bool:
	"""Whether an option covers distance sales of goods and the services of item 10 for its whole period: notified
	before SEPARATE_OPTIONS_FROM. An option without a notice date counts as notified OPTION_NOTICE_DAYS before its
	first day, the latest date of a notice for that first day (item 10(4); Part One, item 4(5)(c))."""
	return (notified or first - timedelta(days=OPTION_NOTICE_DAYS)) < SEPARATE_OPTIONS_FROM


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
