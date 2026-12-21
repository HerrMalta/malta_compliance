"""Return of the Union scheme for a calendar quarter (Mini One Stop Shop until 2021-06-30, One Stop Shop from
2021-07-01), computed from the lines booked with a tax category of the Union scheme (categories.UNION_SCHEME): per
Member State where they take place and rate the taxable amount and the VAT of the supplies of the quarter, the
corrections of earlier quarters, the balance per Member State and the total payable (docs/oss.md). Imports no Frappe;
amounts are cents of the euro, exact as booked (Regulation (EU) No 282/2011 art. 60).
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

from malta_compliance.vat import oss_rules
from malta_compliance.vat.categories import UNION_GOODS as GOODS
from malta_compliance.vat.categories import UNION_SERVICES as SERVICES
from malta_compliance.vat.oss_rules import MALTA, OUTSIDE_EU

PARTS = ((SERVICES, "Services supplied from Malta"), (GOODS, "Goods dispatched or transported from Malta"))
STANDARD = "standard"
REDUCED = "reduced"


@dataclass(frozen=True)
class Sale:
	"""The lines of a submitted sales invoice, credit note or debit note with a category of the Union scheme taking
	place in one state at one rate. part: SERVICES or GOODS. state: VAT code of the Member State of consumption, MALTA
	or OUTSIDE_EU for lines taking place there, "" when unknown. net and vat: the taxable amount and the VAT of the
	lines, negative on a credit note. against: the invoice a credit note or debit note corrects; against_date: the
	posting date of the supply it corrects. undecided: the reason why the app does not decide the place, for lines
	entered under the customer's country. note: a further note on the lines."""

	doctype: str
	name: str
	posting_date: date
	party: str
	category: str
	part: str
	state: str
	net: int
	vat: int
	against: str | None = None
	against_date: date | None = None
	currency: str = "EUR"
	undecided: str = ""
	note: str = ""


@dataclass(frozen=True)
class Rate:
	"""The VAT rates of a Member State from first to last (None: open): the standard rate and the reduced rates."""

	state: str
	first: date
	last: date | None
	standard: float
	reduced: tuple[float, ...] = ()


@dataclass
class Return:
	"""supplies: [taxable amount, VAT] per (part, state, rate type, rate); entries: the sales of each. corrections:
	VAT per (year, quarter, state) of earlier quarters corrected in this return. amendments: credit notes that amend
	a return of the Mini One Stop Shop, with the quarter amended. late: credit notes for a quarter whose correction
	period has ended, to be settled with the Member State of consumption. balances: VAT per state of the supplies
	and corrections."""

	year: int
	number: int
	scheme: oss_rules.Scheme
	supplies: dict[tuple, list[int]] = field(default_factory=dict)
	entries: dict[tuple, list[Sale]] = field(default_factory=dict)
	corrections: dict[tuple[int, int, str], int] = field(default_factory=dict)
	correction_entries: dict[tuple[int, int, str], list[Sale]] = field(default_factory=dict)
	amendments: list[tuple[Sale, tuple[int, int]]] = field(default_factory=list)
	late: list[Sale] = field(default_factory=list)
	counted: list[Sale] = field(default_factory=list)
	notes: list[str] = field(default_factory=list)

	@property
	def label(self) -> str:
		return oss_rules.quarter_label(self.year, self.number)

	@property
	def due(self) -> date:
		return oss_rules.due_date(self.year, self.number)

	@property
	def balances(self) -> dict[str, int]:
		found = defaultdict(int)
		for (_part, state, _type, _rate), (_net, vat) in self.supplies.items():
			found[state] += vat
		for (_year, _number, state), vat in self.corrections.items():
			found[state] += vat
		return dict(sorted(found.items()))

	@property
	def total(self) -> int:
		"""VAT payable for all Member States: negative balances are not taken into account."""
		return sum(vat for vat in self.balances.values() if vat > 0)

	@property
	def refunds(self) -> dict[str, int]:
		"""Amounts each Member State with a negative balance reimburses directly."""
		return {state: -vat for state, vat in self.balances.items() if vat < 0}


def rates_on(rates: list[Rate], state: str, on: date) -> Rate | None:
	for rate in rates:
		if rate.state == state and rate.first <= on and (rate.last is None or on <= rate.last):
			return rate
	return None


def applied_rate(rate: Rate | None, net: int, vat: int) -> tuple[str | None, float | None]:
	"""Type and value of the rate of the state that gives the VAT of a sale, within the rounding of its lines; (None,
	None) where no rate of the state does."""
	if rate is None or not net:
		return None, None
	candidates = [(STANDARD, rate.standard)] + [(REDUCED, value) for value in rate.reduced]
	tolerance = max(2, abs(vat) // 100)
	kind, value = min(candidates, key=lambda c: abs(vat - net * c[1] / 100))
	if abs(vat - net * value / 100) > tolerance:
		return None, None
	return kind, value


def compute(sales: list[Sale], rates: list[Rate], year: int, number: int) -> Return:
	"""The return of the quarter from the sales posted in it, without those of a net amount and a VAT of 0. The rate of a
	line correcting a sale is the one in force on the date of that sale."""
	first, last = oss_rules.quarter_bounds(year, number)
	result = Return(year, number, oss_rules.scheme(last))
	for sale in sorted(sales, key=lambda s: (s.posting_date, s.name)):
		if not first <= sale.posting_date <= last or not (sale.net or sale.vat):
			continue
		if sale.note:
			result.notes.append(f"{sale.name}: {sale.note}.")
		if sale.undecided:
			result.notes.append(
				f"{sale.name}: place of supply not decided ({sale.undecided.removeprefix(f'{sale.name}: ')}); taken "
				f"from the customer's country{f', {sale.state}' if sale.state else ''}."
			)
		if not sale.state:
			result.notes.append(f"{sale.name}: no Member State of consumption (customer country); not counted.")
			continue
		if sale.state == MALTA:
			result.notes.append(
				f"{sale.name}: a supply taking place in Malta is declared in the VAT return, not in the Union "
				"scheme; not counted."
			)
			continue
		if sale.state == OUTSIDE_EU:
			result.notes.append(
				f"{sale.name}: a supply taking place outside the EU is not declared in the Union scheme; not counted."
			)
			continue
		if sale.currency != "EUR":
			result.notes.append(
				f"{sale.name}: invoiced in {sale.currency}; the return converts at the rate of the European Central "
				"Bank on the last day of the quarter, the books at the rate of the invoice. Counted as booked."
			)
		if sale.part == GOODS and not result.scheme.goods:
			result.notes.append(
				f"{sale.name}: distance sales of goods are not declared in the {result.scheme.name}; not counted."
			)
			continue
		if sale.against_date and sale.against_date < first:
			correct(result, sale)
			continue
		on = sale.against_date or sale.posting_date
		kind, value = applied_rate(rates_on(rates, sale.state, on), sale.net, sale.vat)
		if kind is None:
			result.notes.append(
				f"{sale.name}: VAT {money(sale.vat)} on {money(sale.net)} matches no rate of {sale.state} on "
				f"{on.isoformat()} in Malta OSS VAT Rate; shown without a rate type."
			)
			value = round(sale.vat * 100 / sale.net, 2) if sale.net else None
		key = (sale.part, sale.state, kind or "", value)
		amounts = result.supplies.setdefault(key, [0, 0])
		amounts[0] += sale.net
		amounts[1] += sale.vat
		result.entries.setdefault(key, []).append(sale)
		result.counted.append(sale)
	for (part, state, _kind, _value), (net, _vat) in result.supplies.items():
		if net < 0:
			result.notes.append(
				f"{state}: the supplies of the quarter ({part}) are negative; the part of the return on supplies "
				"cannot be negative."
			)
	result.notes = list(dict.fromkeys(result.notes))
	return result


def correct(result: Return, sale: Sale) -> None:
	"""A credit note or debit note for a sale of an earlier quarter: a correction in this return, an amendment of a
	return of the Mini One Stop Shop, or outside the scheme after the correction period."""
	original = oss_rules.quarter(sale.against_date)
	if oss_rules.scheme(sale.against_date).amend_original:
		result.amendments.append((sale, original))
		return
	if result.due > oss_rules.correction_deadline(*original):
		result.late.append(sale)
		return
	key = (*original, sale.state)
	result.corrections[key] = result.corrections.get(key, 0) + sale.vat
	result.correction_entries.setdefault(key, []).append(sale)
	result.counted.append(sale)


def money(cents: int) -> str:
	return f"{cents / 100:,.2f}"
