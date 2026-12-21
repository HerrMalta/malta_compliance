"""Place of supply of a sale by a supplier established only in Malta under the Third Schedule to the VAT Act
(docs/place-of-supply.md): goods by Part One, services by the rule of Part Two named on the item, and
telecommunications, broadcasting and electronic services and distance sales of goods with the place-of-supply
threshold and the options (docs/oss.md); the exemptions of exports and intra-Community supplies; the tax categories
fitting each place; and the evidence of the customer's location. Imports no Frappe; amounts are cents of the euro.
"""

from dataclasses import dataclass, field
from datetime import date

from malta_compliance.tax.rules import NotCovered
from malta_compliance.vat import oss_rules
from malta_compliance.vat.oss_rules import (
	ACTIVITY,
	ADMISSION,
	ANCILLARY_TRANSPORT,
	BOAT_HIRE,
	BY_THIRD_PARTY,
	EXCISE,
	GENERAL_RULE,
	GOODS,
	GOODS_TRANSPORT,
	GOODS_TRANSPORT_ACROSS,
	IMMOVABLE,
	INTERMEDIARY,
	INTRA_TRANSPORT,
	ITEM_11,
	LONG_HIRE,
	MALTA,
	MARGIN,
	MOVABLE_WORK,
	NETWORK,
	NEW_MEANS,
	ON_BOARD,
	ON_BOARD_GOODS,
	OUTSIDE_EU,
	PASSENGERS,
	PASSENGERS_ACROSS,
	RESTAURANT,
	SERVICES,
	SHORT_HIRE,
	SINGLE_ITEM_EVIDENCE,
	SUPPLIER,
	TBE,
	WITH_CREDIT,
	WITHOUT_CREDIT,
	is_member_state,
)

GENERAL_BUSINESS = "VAT Act, Third Schedule, Part Two, item 2(a)"
# A threshold counting every kind of supply, to accumulate the values of a year.
ALL_KINDS = oss_rules.Threshold(date.min, None, 0, True, False, "")

# Facts of a sale named by MissingFact.field: the input of the method vat/sale.py and the field of the Sales Invoice.
CUSTOMER_COUNTRY = "country"
TRANSPORT_END = "transport_end"


class MissingFact(ValueError):
	"""The place of supply depends on a fact the sale does not give. field: CUSTOMER_COUNTRY or TRANSPORT_END;
	provision: the provision that needs it."""

	def __init__(self, message: str, field: str = CUSTOMER_COUNTRY, provision: str = ""):
		super().__init__(message)
		self.field = field
		self.provision = provision


class UnknownCountry(MissingFact):
	"""The place of supply depends on the customer's country, which the sale does not name."""

	def __init__(self, message: str, provision: str = ""):
		super().__init__(message, CUSTOMER_COUNTRY, provision)


@dataclass(frozen=True)
class Line:
	"""The part of a sales invoice made up by one kind of supply (oss_rules.KINDS) with the same item facts. net: the
	net amount, negative on a credit note. country: ISO code of the customer's country, "" when unknown. business:
	the customer has communicated a VAT identification number. dispatched: goods dispatched or transported by or for
	the supplier. against: the invoice corrected by a credit note or by a debit note (ERPNext field "Is Rate
	Adjustment Entry (Debit Note)"). rule: oss_rules.SERVICE_RULES, "" for the general rule. special:
	oss_rules.SPECIAL_GOODS. exemption: oss_rules.EXEMPTIONS, with its item of the Fifth Schedule. place_country: ISO
	code of the country of the property, event, work or goods (oss_rules.AT_PLACE), "" for Malta. virtual: the event
	or activity is streamed or made virtually available. transport_end: ISO code of the country where the transport of
	the goods ends; set without dispatched, the customer transports them. installed: goods installed or assembled by
	or for the supplier. proof: proof other than a VAT number that a customer outside the Community is a taxable
	person. triangular: the sale is part of a chain of supplies. vat_country: ISO code of the Member State that issued
	the customer's VAT number, "" when unknown. capital_asset: every item row of the line is the sale of a fixed
	asset. corrects: the lines of the corrected invoice the line may correct, each by its facts (Line.facts)."""

	invoice: str
	posting_date: date
	kind: str
	net: int
	country: str
	business: bool
	dispatched: bool = False
	against: str | None = None
	rule: str = ""
	special: str = ""
	exemption: str = ""
	exemption_item: str = ""
	place_country: str = ""
	virtual: bool = False
	transport_end: str = ""
	installed: bool = False
	proof: bool = False
	triangular: bool = False
	vat_country: str = ""
	capital_asset: bool = False
	corrects: tuple = ()

	@property
	def facts(self) -> tuple:
		"""Identifies the line among the lines of its invoice."""
		return (self.kind, self.rule, self.special, self.exemption, self.exemption_item, self.corrects)

	@property
	def key(self) -> tuple:
		"""Identifies the line among the lines of the seller."""
		return (self.invoice, *self.facts)

	@property
	def taxable_customer(self) -> bool:
		"""The customer counts as a taxable person: by a VAT number, or outside the Community by other proof
		(Regulation (EU) No 282/2011 art. 18(1) to (3))."""
		if self.business:
			return True
		outside = self.country not in ("", MALTA) and not is_member_state(self.country, self.posting_date)
		return self.proof and outside

	@property
	def origin(self) -> str:
		"""Country where the goods are at the handover or when their transport begins."""
		return self.place_country or MALTA

	@property
	def destination(self) -> str:
		"""Country where the transport of the goods ends: transport_end, else the customer's country for goods
		dispatched by or for the supplier; "" for goods not transported or a customer without a country."""
		return self.transport_end or (self.country if self.dispatched else "")


@dataclass(frozen=True)
class Place:
	"""where: MALTA, the ISO code of another Member State, or OUTSIDE_EU. consumer_abroad: a supply to a consumer
	taking place in another Member State, whose VAT is due there. reverse_charge: a supply to a business customer in
	another Member State, which pays the VAT. exemption: WITH_CREDIT or WITHOUT_CREDIT for an exempt supply in Malta,
	with its source. intra_community: an intra-Community supply of goods, exempt under the Fifth Schedule, Part One,
	item 3. business_abroad: a service of Part Two, items 4, 5(1), 6(1), 7, 8(1) or 9 to a taxable person taking place
	in another Member State."""

	where: str
	source: str
	consumer_abroad: bool = False
	reverse_charge: bool = False
	exemption: str = ""
	exemption_source: str = ""
	intra_community: bool = False
	business_abroad: bool = False


@dataclass(frozen=True)
class Evidence:
	"""An item of evidence of the customer's location (oss_rules.EVIDENCE) naming a country, with who provided it
	(oss_rules.PROVIDERS)."""

	kind: str
	country: str
	provided_by: str


@dataclass
class YearState:
	"""The place-of-supply threshold in a calendar year. preceding: the value counted in the preceding year under
	the version in force on the first day of the year (or of the threshold). running: per counted line of the year
	the total after it and whether the threshold is exceeded from it on. crossing: the line by which the threshold
	is exceeded during the year."""

	year: int
	threshold: oss_rules.Threshold | None
	preceding: int = 0
	running: list[tuple[Line, int, bool]] = field(default_factory=list)
	crossing: Line | None = None

	@property
	def total(self) -> int:
		return self.running[-1][1] if self.running else 0

	@property
	def preceding_exceeded(self) -> bool:
		return bool(self.threshold) and self.preceding > self.threshold.amount * 100


def distance_sale(line: Line) -> bool:
	"""An intra-Community distance sale of goods from Malta counted by the threshold (Third Schedule, Part One, item
	4(1) and (5)): dispatched by or for the supplier from Malta to a customer without a VAT number in another Member
	State, neither new means of transport, nor installed, nor under the margin scheme, nor part of a chain."""
	return (
		line.kind == GOODS
		and line.dispatched
		and not line.business
		and not line.installed
		and not line.triangular
		and line.origin == MALTA
		and line.special not in (NEW_MEANS, MARGIN, ON_BOARD_GOODS, NETWORK)
		and is_member_state(line.destination, line.posting_date)
	)


def counts(line: Line, version: oss_rules.Threshold) -> bool:
	"""Whether a line counts towards the threshold: a service of item 10 to a consumer in another Member State or,
	when the version counts goods, a distance sale of goods."""
	if line.kind == TBE:
		return not line.business and is_member_state(line.country, line.posting_date)
	return version.goods and distance_sale(line)


def is_tbe_consumer(line: Line) -> bool:
	"""A service of item 10 to a consumer, wherever the consumer is; the lines of the evidence limit."""
	return line.kind == TBE and not line.business


def within(periods, on: date) -> bool:
	return any((first is None or first <= on) and (last is None or on <= last) for first, last in periods)


def fifth_source(line: Line) -> str:
	"""The provision of the exemption marked on the line."""
	text = f"VAT Act, Fifth Schedule, {oss_rules.EXEMPTION_PART[line.exemption]}"
	return f"{text}, {line.exemption_item}" if line.exemption_item else text


def joined(own, other) -> list[tuple]:
	"""The option periods of one kind as (first, last), with the periods of the other kind's options covering both
	kinds (oss_rules.joint_option). A period is (first, last) or (first, last, date of the notice)."""
	periods = [(first, last) for first, last, *_notice in own]
	for first, last, *notice in other:
		if oss_rules.joint_option(first, notice[0] if notice else None) and (first, last) not in periods:
			periods.append((first, last))
	return periods


class Seller:
	"""The sales of a supplier established only in Malta with the periods of its options for the place of supply in
	the customer's Member State (options: services of item 10; goods_options: distance sales of goods, the same
	periods when None; each (first, last) or (first, last, date of the notice)) and of its registrations under the
	Union scheme, as (first, last) with None for open. An option notified before oss_rules.SEPARATE_OPTIONS_FROM
	covers both kinds; one without a notice date counts as notified 30 days before its first day. Decides the place
	of supply of each line from the sales of its year and of the preceding year. originals: lines of corrected
	invoices outside the sales of these years, which decide the lines correcting them and count towards no total."""

	def __init__(self, lines, options=(), registrations=(), goods_options=None, originals=()):
		self.lines = sorted(lines, key=lambda line: (line.posting_date, line.invoice))
		self.originals = list(originals)
		self._of_invoice: dict[str, list[Line]] = {}
		for line in (*self.originals, *self.lines):
			self._of_invoice.setdefault(line.invoice, []).append(line)
		services = list(options)
		goods = services if goods_options is None else list(goods_options)
		self.options = joined(services, goods)
		self.goods_options = joined(goods, services)
		self.registrations = list(registrations)
		self._years: dict[int, YearState] = {}
		self._exceeded: dict[tuple, bool] = {}
		self._preceding: dict[tuple[int, date], bool] = {}

	def by_year(self, year: int) -> list[Line]:
		return [line for line in self.lines if line.posting_date.year == year]

	def year(self, year: int) -> YearState:
		"""The threshold in the year, computed once."""
		if year in self._years:
			return self._years[year]
		lines = self.by_year(year)
		start = oss_rules.threshold(date(year, 1, 1)) or next(
			(v for v in (oss_rules.threshold(line.posting_date) for line in lines) if v), None
		)
		state = YearState(year, start)
		if start is not None:
			state.preceding = self._preceding_total(year, start)
		services = goods = 0
		exceeded = False
		for line in lines:
			version = oss_rules.threshold(line.posting_date)
			if version is None:
				continue
			supply = self.corrected(line)
			# Distance sales of goods of the whole year count once a version counts goods (docs/oss.md, "Readings").
			if not counts(supply, ALL_KINDS):
				self._exceeded[line.key] = exceeded or self._preceding_exceeded(year, version)
				continue
			if supply.kind == TBE:
				services += line.net
			else:
				goods += line.net
			total = services + (goods if version.goods else 0)
			if not exceeded and total > version.amount * 100:
				exceeded = True
				state.crossing = line
			flag = exceeded or self._preceding_exceeded(year, version)
			self._exceeded[line.key] = flag
			state.running.append((line, total, flag))
		self._years[year] = state
		return state

	def _preceding_total(self, year: int, version: oss_rules.Threshold) -> int:
		"""The value of the preceding year counted by the version, a correcting line by the supply it corrects."""
		return sum(line.net for line in self.by_year(year - 1) if counts(self.corrected(line), version))

	def _preceding_exceeded(self, year: int, version: oss_rules.Threshold) -> bool:
		key = (year, version.first)
		if key not in self._preceding:
			self._preceding[key] = self._preceding_total(year, version) > version.amount * 100
		return self._preceding[key]

	def exceeded(self, line: Line) -> bool:
		"""Whether the threshold is exceeded for the line: in the preceding year, or in its year by the line or before
		it. A line not among the seller's lines is decided as if it were added to them."""
		if line.key not in self._exceeded:
			self.year(line.posting_date.year)
		if line.key in self._exceeded:
			return self._exceeded[line.key]
		return Seller(
			[*self.lines, line], self.options, self.registrations, self.goods_options, self.originals
		).exceeded(line)

	def opted(self, on: date, kind: str = TBE) -> bool:
		"""Whether the place of supply in the customer's Member State applies by option on the date to supplies of the
		kind: an option of the kind or covering both kinds, or a registration under the Union scheme when the
		threshold counts it as the option."""
		if within(self.goods_options if kind == GOODS else self.options, on):
			return True
		version = oss_rules.threshold(on)
		return bool(version and version.registration_is_option and within(self.registrations, on))

	def registered(self, on: date) -> bool:
		"""Whether a registration under the Union scheme covers the date."""
		return within(self.registrations, on)

	def of_invoice(self, name: str) -> list[Line]:
		"""The lines of an invoice, empty for one not known to the seller."""
		return self._of_invoice.get(name, [])

	def candidates(self, line: Line) -> list[Line]:
		"""The lines of the corrected invoice a line of a credit note or debit note may correct, the most similar first:
		those named in corrects, else those of the same kind and item facts, else of the same kind and rule, else of the
		same kind, else every line. Empty for a line correcting no invoice known to the seller."""
		if not line.against or line.against == line.invoice:
			return []
		found = self.of_invoice(line.against)
		named = [o for o in found if o.facts in line.corrects]
		found = named or found
		same = found
		for facts in (
			lambda o: (o.kind, o.rule, o.special, o.exemption, o.exemption_item),
			lambda o: (o.kind, o.rule, o.special),
			lambda o: o.kind,
		):
			alike = [o for o in found if facts(o) == facts(line)]
			if alike:
				same = alike
				break
		return [*same, *(o for o in named if o not in same)]

	def original(self, line: Line) -> Line | None:
		"""The first of candidates; None for a line without one."""
		return next(iter(self.candidates(line)), None)

	def corrected(self, line: Line) -> Line:
		"""The first of supplies, which decides the place, the threshold and the category of the line."""
		original = self.original(line)
		return line if original is None else self.corrected(original)

	def supplies(self, line: Line) -> list[Line]:
		"""The lines whose supply the line may belong to: for a line correcting an invoice those of its candidates,
		otherwise the line itself."""
		found = self.candidates(line)
		return [supply for original in found for supply in self.supplies(original)] if found else [line]

	def place(self, line: Line) -> Place:
		"""The place of supply of the line. A credit note or debit note takes the place of the invoice it corrects.
		Raises NotCovered for a case the app does not decide (docs/place-of-supply.md, "Not covered") and MissingFact
		when a fact deciding the place is missing."""
		line = self.corrected(line)
		on = line.posting_date
		if on < oss_rules.RULES_FROM:
			raise NotCovered(f"{line.invoice}: no rule of the app covers {on.isoformat()}")
		if line.kind == TBE:
			return self._tbe(line, on)
		if line.kind == GOODS:
			return self._goods(line, on)
		return self._service(line, on)

	def _malta(self, line: Line, source: str) -> Place:
		if line.exemption:
			return Place(MALTA, source, exemption=line.exemption, exemption_source=fifth_source(line))
		return Place(MALTA, source)

	def _customer(self, line: Line, on: date, source: str, consumer: bool) -> Place:
		"""The place where the customer is established or resides."""
		if not line.country:
			raise UnknownCountry(f"{line.invoice}: the customer's country is unknown", source)
		if line.country == MALTA:
			return self._malta(line, source)
		if is_member_state(line.country, on):
			return Place(line.country, source, consumer_abroad=consumer, reverse_charge=not consumer)
		return Place(OUTSIDE_EU, source)

	def _at(self, line: Line, on: date, source: str) -> Place:
		"""The place named on the sale for a service of oss_rules.AT_PLACE."""
		where = line.place_country or MALTA
		if where == MALTA:
			return self._malta(line, source)
		if is_member_state(where, on):
			taxable = line.taxable_customer
			return Place(where, source, consumer_abroad=not taxable, business_abroad=taxable)
		return Place(OUTSIDE_EU, source)

	def _general(self, line: Line, on: date) -> Place:
		if line.taxable_customer:
			return self._customer(line, on, oss_rules.source(oss_rules.SERVICE_BUSINESS, on), consumer=False)
		return self._malta(line, oss_rules.source(oss_rules.SERVICE_CONSUMER, on))

	def _tbe(self, line: Line, on: date) -> Place:
		rule = oss_rules.tbe_rule(on)
		if not line.country:
			raise UnknownCountry(f"{line.invoice}: the customer's country is unknown", rule.source)
		if line.taxable_customer:
			return self._general(line, on)
		if line.country == MALTA:
			return self._malta(line, rule.source)
		if not is_member_state(line.country, on):
			return Place(OUTSIDE_EU, rule.source)
		if rule.consumer_eu == SUPPLIER:
			return self._malta(line, rule.source)
		if rule.threshold and not (self.exceeded(line) or self.opted(on, TBE)):
			return self._malta(line, oss_rules.threshold(on).source)
		return Place(line.country, rule.source, consumer_abroad=True)

	def _service(self, line: Line, on: date) -> Place:
		rule = line.rule or GENERAL_RULE
		taxable = line.taxable_customer
		if rule == GENERAL_RULE:
			return self._general(line, on)
		if rule in ITEM_11:
			if taxable:
				return self._general(line, on)
			source = oss_rules.source(rule, on)
			if not line.country:
				raise UnknownCountry(f"{line.invoice}: the customer's country is unknown", source)
			if line.country != MALTA and not is_member_state(line.country, on):
				return Place(OUTSIDE_EU, source)
			return self._general(line, on)
		if rule in (IMMOVABLE, PASSENGERS, RESTAURANT, ON_BOARD, SHORT_HIRE):
			return self._at(line, on, oss_rules.source(rule, on))
		if rule == PASSENGERS_ACROSS:
			raise NotCovered(
				f"{line.invoice}: passenger transport through several countries takes place in proportion to the "
				f"distances covered ({oss_rules.source(rule, on)})"
			)
		if taxable and rule in (INTERMEDIARY, GOODS_TRANSPORT, GOODS_TRANSPORT_ACROSS, INTRA_TRANSPORT):
			return self._general(line, on)
		if rule in (INTERMEDIARY, GOODS_TRANSPORT, INTRA_TRANSPORT):
			return self._at(line, on, oss_rules.source(rule, on))
		if rule == GOODS_TRANSPORT_ACROSS:
			raise NotCovered(
				f"{line.invoice}: transport of goods through several countries for a non-taxable person takes place "
				f"in proportion to the distances covered ({oss_rules.source(rule, on)})"
			)
		if rule in (ADMISSION, ACTIVITY):
			return self._event(line, on, rule, taxable)
		if rule in (ANCILLARY_TRANSPORT, MOVABLE_WORK):
			if taxable:
				return self._general(line, on)
			key = oss_rules.ANCILLARY_CONSUMER if rule == ANCILLARY_TRANSPORT else oss_rules.WORK_CONSUMER
			return self._at(line, on, oss_rules.source(key, on))
		if rule in (LONG_HIRE, BOAT_HIRE):
			if taxable or on < date(2013, 1, 1):
				return self._general(line, on)
			if rule == BOAT_HIRE and line.origin == MALTA:
				return self._malta(line, oss_rules.source(oss_rules.BOAT_CONSUMER, on))
			return self._customer(line, on, oss_rules.source(oss_rules.HIRE_CONSUMER, on), consumer=True)
		raise NotCovered(f"{line.invoice}: no rule of the app is named {rule}")

	def _event(self, line: Line, on: date, rule: str, taxable: bool) -> Place:
		"""Admission to an event and cultural, artistic, sporting, scientific, educational, entertainment or similar
		activities (Part Two, item 6)."""
		if on < date(2011, 1, 1):
			return self._at(line, on, oss_rules.source(oss_rules.EVENT_BUSINESS, on))
		virtual_rules = on >= date(2025, 1, 1)
		if taxable:
			if rule == ACTIVITY or (line.virtual and virtual_rules):
				return self._general(line, on)
			return self._at(line, on, oss_rules.source(oss_rules.EVENT_BUSINESS, on))
		if line.virtual and virtual_rules:
			return self._customer(line, on, oss_rules.source(oss_rules.EVENT_STREAMED, on), consumer=True)
		return self._at(line, on, oss_rules.source(oss_rules.EVENT_CONSUMER, on))

	def _goods(self, line: Line, on: date) -> Place:
		source = oss_rules.source
		if line.triangular:
			raise NotCovered(
				f"{line.invoice}: in a chain of supplies the transport belongs to one supply of the chain "
				f"({source(oss_rules.GOODS_CHAIN, on)})"
			)
		if line.special == NETWORK:
			raise NotCovered(
				f"{line.invoice}: gas, electricity, heat or cooling through a network ({source(oss_rules.GOODS_NETWORK, on)})"
			)
		if line.special == ON_BOARD_GOODS:
			return self._goods_at(line, on, line.origin, source(oss_rules.GOODS_ON_BOARD, on))
		if line.installed:
			where = line.destination or line.origin
			return self._goods_at(line, on, where, source(oss_rules.GOODS_INSTALLED, on))
		if not (line.dispatched or line.transport_end):
			return self._goods_at(line, on, line.origin, source(oss_rules.GOODS_AT_HANDOVER, on))
		destination = line.destination
		if not destination:
			raise MissingFact(
				f"{line.invoice}: the country where the transport of the goods ends is unknown",
				TRANSPORT_END,
				source(oss_rules.GOODS_TRANSPORTED, on),
			)
		if line.origin != MALTA:
			return self._goods_from_abroad(line, on, destination)
		if destination == MALTA:
			return self._malta(line, source(oss_rules.GOODS_TRANSPORTED, on))
		if not is_member_state(destination, on):
			return self._export(line, on)
		if line.business and line.special != MARGIN and is_member_state(line.vat_country or line.country, on):
			return Place(
				MALTA,
				source(oss_rules.GOODS_TRANSPORTED, on),
				exemption=WITH_CREDIT,
				exemption_source=source(oss_rules.INTRA_SUPPLY, on),
				intra_community=True,
			)
		if line.special == NEW_MEANS:
			return Place(
				MALTA,
				source(oss_rules.GOODS_TRANSPORTED, on),
				exemption=WITH_CREDIT,
				exemption_source=source(oss_rules.INTRA_NEW_MEANS, on),
				intra_community=True,
			)
		if not line.dispatched or line.business:
			return self._malta(line, source(oss_rules.GOODS_TRANSPORTED, on))
		if line.special == MARGIN:
			return self._malta(line, source(oss_rules.DISTANCE_MARGIN, on))
		if on < oss_rules.DISTANCE_SALES_FROM:
			if line.special == EXCISE:
				return Place(destination, source(oss_rules.DISTANCE_SALE, on), consumer_abroad=True)
			raise NotCovered(
				f"{line.invoice}: distance sales of goods before {oss_rules.DISTANCE_SALES_FROM.isoformat()} "
				"followed the threshold of each Member State of arrival, which the app does not cover"
			)
		if self.exceeded(line) or self.opted(on, GOODS):
			return Place(destination, oss_rules.DISTANCE_SALES_SOURCE, consumer_abroad=True)
		return self._malta(line, oss_rules.threshold(on).source)

	def _goods_at(self, line: Line, on: date, where: str, source: str) -> Place:
		"""Goods taking place where they are: in Malta, or abroad without the Union scheme."""
		if where == MALTA:
			return self._malta(line, source)
		return Place(where if is_member_state(where, on) else OUTSIDE_EU, source)

	def _export(self, line: Line, on: date) -> Place:
		"""Goods transported from Malta to a destination outside the Community: exempt with credit when the seller
		transports them or a purchaser not established in Malta does (Fifth Schedule, Part One, item 1)."""
		transported = oss_rules.source(oss_rules.GOODS_TRANSPORTED, on)
		if line.dispatched:
			key = oss_rules.EXPORT_BY_SELLER
		elif not line.country:
			raise UnknownCountry(
				f"{line.invoice}: the customer's country is unknown",
				oss_rules.source(oss_rules.EXPORT_BY_PURCHASER, on),
			)
		elif line.country != MALTA:
			key = oss_rules.EXPORT_BY_PURCHASER
		else:
			return self._malta(line, transported)
		return Place(MALTA, transported, exemption=WITH_CREDIT, exemption_source=oss_rules.source(key, on))

	def _goods_from_abroad(self, line: Line, on: date, destination: str) -> Place:
		"""Goods transported from a country other than Malta."""
		origin = line.origin
		source = oss_rules.source
		inside = destination == MALTA or is_member_state(destination, on)
		if not is_member_state(origin, on):
			if inside:
				raise NotCovered(
					f"{line.invoice}: goods transported from outside the Community into it take place where they are "
					f"imported or follow the import scheme ({source(oss_rules.GOODS_IMPORTED, on)}; Part One, item 4(2) "
					"and (3)(b), (c))"
				)
			return Place(OUTSIDE_EU, source(oss_rules.GOODS_TRANSPORTED, on))
		consumer = line.dispatched and not line.business and inside and destination != origin
		excluded = line.special in (NEW_MEANS, MARGIN) or line.installed
		if consumer and not excluded:
			if on < oss_rules.DISTANCE_SALES_FROM:
				raise NotCovered(
					f"{line.invoice}: distance sales of goods before {oss_rules.DISTANCE_SALES_FROM.isoformat()} "
					"followed the threshold of each Member State of arrival, which the app does not cover"
				)
			if destination == MALTA:
				return self._malta(line, oss_rules.DISTANCE_SALES_SOURCE)
			raise NotCovered(
				f"{line.invoice}: a distance sale dispatched from {origin} to {destination} counts towards the "
				f"threshold of {oss_rules.DISTANCE_SALES_SOURCE}, which the app counts for goods dispatched from "
				"Malta only"
			)
		return Place(origin, source(oss_rules.GOODS_TRANSPORTED, on))

	def tbe_consumer_total(self, year: int) -> int:
		"""Value of the services of item 10 to consumers in a year, the measure of the evidence limit."""
		return sum(line.net for line in self.by_year(year) if is_tbe_consumer(self.corrected(line)))

	def single_item_allowed(self, line: Line) -> bool:
		"""Whether one item of evidence from a third party suffices for the line: the services of item 10 to
		consumers did not exceed the limit in the preceding year, nor in the year up to and including the line."""
		rule = oss_rules.evidence_rule(line.posting_date)
		if rule is None or rule.single_item_limit is None:
			return False
		limit = rule.single_item_limit * 100
		year = line.posting_date.year
		if self.tbe_consumer_total(year - 1) > limit:
			return False
		running = 0
		for other in self.by_year(year):
			if is_tbe_consumer(self.corrected(other)):
				running += other.net
				if running > limit:
					return False
			if other is line or other.key == line.key:
				break
		return True


def evidence_check(seller: Seller, line: Line, items: list[Evidence]) -> tuple[bool, str]:
	"""Whether the evidence supports the customer's country of a service of item 10 to a consumer, with the reason.
	Before the evidence rules every line passes."""
	rule = oss_rules.evidence_rule(line.posting_date)
	if rule is None:
		return True, ""
	others = sorted({item.country for item in items if item.country and item.country != line.country})
	if others:
		return False, f"evidence names {', '.join(others)} beside {line.country}"
	agreeing = [item for item in items if item.country == line.country]
	if len(agreeing) >= rule.items:
		return True, f"{len(agreeing)} items name {line.country}"
	third_party = [i for i in agreeing if i.kind in SINGLE_ITEM_EVIDENCE and i.provided_by == BY_THIRD_PARTY]
	if third_party and seller.single_item_allowed(line):
		return True, f"one item from a third party ({third_party[0].kind}) names {line.country}"
	needed = f"{rule.items} non-contradictory items"
	if rule.single_item_limit is not None:
		needed += f", or one item from a third party while these services stay within EUR {rule.single_item_limit:,}"
	return False, f"{len(agreeing)} item(s) name {line.country}; needed: {needed}"


# Tax categories of a sale by its place of supply, for a company registered under Article 10 or Article 11.
MALTA_10 = (
	"VAT Box 18/23 Malta 18%",
	"VAT Box 18a/23a Malta 7%",
	"VAT Box 18b/23b Malta 12%",
	"VAT Box 19/24 Malta 5%",
)
# Supplies in Malta whose VAT the customer pays under a direction of the Commissioner (Fourteenth Schedule, Part
# Five); not decidable from the facts of a sale, so accepted beside MALTA_10.
DANGER_10 = (
	"VAT Box 18 Malta tax in danger customer liable",
	"VAT Box 18a Malta tax in danger customer liable 7%",
	"VAT Box 18b Malta tax in danger customer liable 12%",
	"VAT Box 19 Malta tax in danger customer liable 5%",
)
# The rates of a supply taxable in Malta in percent and their categories (VAT Act art. 19; Eighth Schedule).
MALTA_BY_RATE = dict(zip((18, 7, 12, 5), MALTA_10, strict=True))
WITH_CREDIT_10 = ("VAT Box 20 Exempt with credit or export",)
WITHOUT_CREDIT_10 = ("VAT Box 21 Exempt without credit",)
OUTSIDE_10 = ("VAT Box 2 Supply outside Malta",)
REVERSE_10 = ("VAT Box 1 EU business customer liable",)
UNION_10 = {
	TBE: "VAT Box 2 Services Union scheme",
	SERVICES: "VAT Box 2 Services Union scheme",
	GOODS: "VAT Box 2 Goods distance sales Union scheme",
}
GOODS_MALTA_11 = ("VAT Art 11 Box 1 Sale of goods", "VAT Art 11 Box 1 Sale of capital asset")
SERVICES_MALTA_11 = ("VAT Art 11 Box 2 Services in Malta", "VAT Art 11 Box 2 Sale of capital asset")
OUTSIDE_11 = ("VAT Art 11 Box 2 Services outside Malta",)
GOODS_OUTSIDE_11 = ("VAT Art 11 Box 1 Goods outside Malta",)
REVERSE_11 = ("VAT Art 11 Box 2 Services EU business customer liable",)
UNION_11 = {
	TBE: "VAT Art 11 Box 2 Services Union scheme",
	SERVICES: "VAT Art 11 Box 2 Services Union scheme",
	GOODS: "VAT Art 11 Box 1 Goods distance sales Union scheme",
}


def categories_for(
	found: Place | None, kind: str, article: int, registered: bool, on: date | None = None
) -> tuple[str, ...]:
	"""The tax categories fitting a place of supply, the expected one first: in Malta its rates or its exemption, a
	business customer in another Member State the reverse charge or an intra-Community supply, a consumer in another
	Member State the Union scheme when the company is registered under it and the scheme on the date covers the
	kind (otherwise a supply outside Malta, declared in that state), and outside the EU a supply outside Malta.
	Empty when the place is not decided."""
	if found is None:
		return ()
	union = found.consumer_abroad and registered and (on is None or oss_rules.scheme_covers(kind, on))
	if int(article) == 11:
		if found.where == MALTA:
			return GOODS_MALTA_11 if kind == GOODS else SERVICES_MALTA_11
		if found.reverse_charge:
			return REVERSE_11
		if union:
			return (UNION_11[kind],)
		if kind == GOODS:
			return GOODS_OUTSIDE_11
		return OUTSIDE_11 + REVERSE_11 if found.business_abroad else OUTSIDE_11
	if found.intra_community or found.reverse_charge:
		return REVERSE_10
	if found.where == MALTA:
		if found.exemption == WITH_CREDIT:
			return WITH_CREDIT_10
		if found.exemption == WITHOUT_CREDIT:
			return WITHOUT_CREDIT_10
		return MALTA_10 + DANGER_10
	if union:
		return (UNION_10[kind],)
	return OUTSIDE_10 + REVERSE_10 if found.business_abroad else OUTSIDE_10


def expected_category(
	found: Place,
	kind: str,
	article: int,
	registered: bool,
	on: date | None = None,
	rate: int | None = None,
	capital_asset: bool = False,
) -> str | None:
	"""The category to choose for a line: for a taxable supply in Malta under Article 10 the category of the
	line's Maltese rate (18% when unknown); for goods or services in Malta under Article 11 the sale of a capital
	asset of box 1 or box 2 when capital_asset is true (Sixth Schedule, definition 3(2)); otherwise the first fitting
	category."""
	fitting = categories_for(found, kind, article, registered, on)
	if not fitting:
		return None
	if int(article) != 11 and fitting[0] == MALTA_10[0]:
		return MALTA_BY_RATE.get(rate if rate is not None else 18, fitting[0])
	if fitting in (GOODS_MALTA_11, SERVICES_MALTA_11) and capital_asset:
		return fitting[1]
	return fitting[0]
