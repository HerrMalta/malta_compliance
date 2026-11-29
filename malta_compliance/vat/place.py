"""Place of supply of a sale by a supplier established only in Malta, for the two rules of docs/oss.md: the place of
supply of telecommunications, broadcasting and electronic services by the kind of the item sold (rule 1), and the
place-of-supply threshold with the option for the customer's Member State (rule 2), which keeps services of that
kind and distance sales of goods to consumers in other Member States in Malta. Also the evidence of the customer's
location. Other services and other sales of goods are left to the tax categories of the invoice. Imports no Frappe;
amounts are cents of the euro.
"""

from dataclasses import dataclass, field
from datetime import date

from malta_compliance.tax.rules import NotCovered
from malta_compliance.vat import oss_rules
from malta_compliance.vat.oss_rules import (
	BY_THIRD_PARTY,
	GOODS,
	MALTA,
	OUTSIDE_EU,
	SINGLE_ITEM_EVIDENCE,
	SUPPLIER,
	TBE,
	is_member_state,
)

GENERAL_BUSINESS = "VAT Act, Third Schedule, Part Two, item 2(a)"
# A threshold counting every kind of supply, to accumulate the values of a year.
ALL_KINDS = oss_rules.Threshold(date.min, None, 0, True, False, "")


class UnknownCountry(ValueError):
	"""The place of supply depends on the customer's country, which the sale does not name."""


@dataclass(frozen=True)
class Line:
	"""The part of a submitted sales invoice made up by one kind of supply (oss_rules.KINDS). net: the net amount,
	negative on a credit note. country: ISO code of the customer's country, "" when unknown. business: the customer
	has communicated a VAT identification number. dispatched: goods dispatched or transported by or for the supplier
	from Malta to the customer. against: the invoice a credit note corrects."""

	invoice: str
	posting_date: date
	kind: str
	net: int
	country: str
	business: bool
	dispatched: bool = False
	against: str | None = None


@dataclass(frozen=True)
class Place:
	"""where: MALTA, the ISO code of another Member State, or OUTSIDE_EU. consumer_abroad: a supply to a consumer
	taking place in another Member State, whose VAT is due there. reverse_charge: a supply to a business customer in
	another Member State, which pays the VAT."""

	where: str
	source: str
	consumer_abroad: bool = False
	reverse_charge: bool = False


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


def counts(line: Line, version: oss_rules.Threshold) -> bool:
	"""Whether a line counts towards the threshold: a service of rule 1 or, where the version counts goods, a
	distance sale of goods, to a consumer in another Member State."""
	if line.business or not is_member_state(line.country, line.posting_date):
		return False
	return line.kind == TBE or (version.goods and line.kind == GOODS and line.dispatched)


def is_tbe_consumer(line: Line) -> bool:
	"""A service of rule 1 to a consumer, wherever the consumer is; the lines of the evidence limit."""
	return line.kind == TBE and not line.business


def within(periods, on: date) -> bool:
	return any((first is None or first <= on) and (last is None or on <= last) for first, last in periods)


class Seller:
	"""The sales of a supplier established only in Malta with the periods of its option for the place of supply in
	the customer's Member State and of its registrations under the Union scheme, as (first, last) with None for
	open. Decides the place of supply of each line from the sales of its year and of the preceding year."""

	def __init__(self, lines, options=(), registrations=()):
		self.lines = sorted(lines, key=lambda line: (line.posting_date, line.invoice))
		self.options = list(options)
		self.registrations = list(registrations)
		self._years: dict[int, YearState] = {}
		self._exceeded: dict[tuple[str, str], bool] = {}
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
			state.preceding = sum(line.net for line in self.by_year(year - 1) if counts(line, start))
		services = goods = 0
		exceeded = False
		for line in lines:
			version = oss_rules.threshold(line.posting_date)
			if version is None:
				continue
			# Distance sales of goods of the whole year count once a version counts goods (docs/oss.md, "Readings").
			if not counts(line, ALL_KINDS):
				self._exceeded[(line.invoice, line.kind)] = exceeded or self._preceding_exceeded(year, version)
				continue
			if line.kind == TBE:
				services += line.net
			else:
				goods += line.net
			total = services + (goods if version.goods else 0)
			if not exceeded and total > version.amount * 100:
				exceeded = True
				state.crossing = line
			flag = exceeded or self._preceding_exceeded(year, version)
			self._exceeded[(line.invoice, line.kind)] = flag
			state.running.append((line, total, flag))
		self._years[year] = state
		return state

	def _preceding_exceeded(self, year: int, version: oss_rules.Threshold) -> bool:
		key = (year, version.first)
		if key not in self._preceding:
			preceding = sum(line.net for line in self.by_year(year - 1) if counts(line, version))
			self._preceding[key] = preceding > version.amount * 100
		return self._preceding[key]

	def exceeded(self, line: Line) -> bool:
		"""Whether the threshold is exceeded for the line: in the preceding year, or in its year by the line or before
		it. A line not among the seller's lines is decided as if it were added to them."""
		key = (line.invoice, line.kind)
		if key not in self._exceeded:
			self.year(line.posting_date.year)
		if key in self._exceeded:
			return self._exceeded[key]
		return Seller([*self.lines, line], self.options, self.registrations).exceeded(line)

	def opted(self, on: date) -> bool:
		"""Whether the place of supply in the customer's Member State applies by option on the date: a notified option,
		or a registration under the Union scheme where the threshold counts it as the option."""
		if within(self.options, on):
			return True
		version = oss_rules.threshold(on)
		return bool(version and version.registration_is_option and within(self.registrations, on))

	def registered(self, on: date) -> bool:
		"""Whether a registration under the Union scheme covers the date."""
		return within(self.registrations, on)

	def original(self, line: Line) -> Line | None:
		"""The line of the same kind on the invoice a credit note corrects."""
		if not line.against:
			return None
		return next((o for o in self.lines if o.invoice == line.against and o.kind == line.kind), None)

	def place(self, line: Line) -> Place | None:
		"""The place of supply of the line by the two rules, None where they do not decide it (other services, goods
		not sold at a distance to a consumer in another Member State, goods to a business customer). A credit note
		takes the place of the invoice it corrects. Raises NotCovered before the rules of the register and
		UnknownCountry where the customer's country decides and is unknown."""
		original = self.original(line)
		if original is not None:
			return self.place(original)
		on = line.posting_date
		if line.kind == TBE:
			return self._tbe(line, on)
		if line.kind == GOODS and line.dispatched and not line.business and is_member_state(line.country, on):
			if on < oss_rules.DISTANCE_SALES_FROM:
				raise NotCovered(
					f"{line.invoice}: distance sales of goods before {oss_rules.DISTANCE_SALES_FROM.isoformat()} "
					"followed the threshold of each Member State of arrival, which the app does not cover"
				)
			if self.exceeded(line) or self.opted(on):
				return Place(line.country, oss_rules.DISTANCE_SALES_SOURCE, consumer_abroad=True)
			return Place(MALTA, oss_rules.threshold(on).source)
		return None

	def _tbe(self, line: Line, on: date) -> Place:
		rule = oss_rules.tbe_rule(on)
		if not line.country:
			raise UnknownCountry(f"{line.invoice}: the customer's country is unknown")
		if line.business:
			if line.country == MALTA:
				return Place(MALTA, GENERAL_BUSINESS)
			if is_member_state(line.country, on):
				return Place(line.country, GENERAL_BUSINESS, reverse_charge=True)
			return Place(OUTSIDE_EU, GENERAL_BUSINESS)
		if line.country == MALTA:
			return Place(MALTA, rule.source)
		if not is_member_state(line.country, on):
			return Place(OUTSIDE_EU, rule.source)
		if rule.consumer_eu == SUPPLIER:
			return Place(MALTA, rule.source)
		if rule.threshold and not (self.exceeded(line) or self.opted(on)):
			return Place(MALTA, oss_rules.threshold(on).source)
		return Place(line.country, rule.source, consumer_abroad=True)

	def tbe_consumer_total(self, year: int) -> int:
		"""Value of the services of rule 1 to consumers in a year, the measure of the evidence limit."""
		return sum(line.net for line in self.by_year(year) if is_tbe_consumer(line))

	def single_item_allowed(self, line: Line) -> bool:
		"""Whether one item of evidence from a third party suffices for the line: the services of rule 1 to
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
			if is_tbe_consumer(other):
				running += other.net
				if running > limit:
					return False
			if other is line or (other.invoice, other.kind) == (line.invoice, line.kind):
				break
		return True


def evidence_check(seller: Seller, line: Line, items: list[Evidence]) -> tuple[bool, str]:
	"""Whether the evidence supports the customer's country of a service of rule 1 to a consumer, with the reason.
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
MALTA_10 = ("VAT Box 18/23 Malta 18%", "VAT Box 18a/23a Malta 7%", "VAT Box 18b/23b Malta 12%", "VAT Box 19/24 Malta 5%")
MALTA_11 = ("VAT Art 11 Box 2 Services in Malta", "VAT Art 11 Box 1 Sale of goods")
OUTSIDE_10 = ("VAT Box 2 Supply outside Malta",)
OUTSIDE_11 = ("VAT Art 11 Box 2 Services outside Malta",)
REVERSE_10 = ("VAT Box 1 EU business customer liable",)
REVERSE_11 = ("VAT Art 11 Box 2 Services EU business customer liable",)
UNION_10 = {TBE: "VAT Box 2 Services Union scheme", GOODS: "VAT Box 2 Goods distance sales Union scheme"}
UNION_11 = {TBE: "VAT Art 11 Box 2 Services Union scheme", GOODS: "VAT Art 11 Box 1 Goods distance sales Union scheme"}


def categories_for(found: Place | None, kind: str, article: int, registered: bool) -> tuple[str, ...]:
	"""The tax categories that fit a place of supply: in Malta its rates, a business customer in another Member State
	the reverse charge, a consumer in another Member State the Union scheme where the company is registered under it
	(otherwise a supply outside Malta, declared in that state), and outside the EU a supply outside Malta. Empty
	where the rules do not decide the place."""
	if found is None:
		return ()
	eleven = int(article) == 11
	if found.where == MALTA:
		return MALTA_11 if eleven else MALTA_10
	if found.reverse_charge:
		return REVERSE_11 if eleven else REVERSE_10
	if found.consumer_abroad and registered:
		return ((UNION_11 if eleven else UNION_10)[kind],)
	return OUTSIDE_11 if eleven else OUTSIDE_10
