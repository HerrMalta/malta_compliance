"""Tests of the rules on the place of supply of telecommunications, broadcasting and electronic services and of
distance sales of goods, of the place-of-supply threshold with the option, of the evidence of the customer's
location and of the return of the Union scheme (docs/oss.md). All figures are invented. The modules under test
import no Frappe, so the tests also run without a site.

Run: bench --site <test site> run-tests --module malta_compliance.tests.test_oss
  or: python -m unittest malta_compliance.tests.test_oss
"""

import unittest
from datetime import date

from malta_compliance.tax.rules import NotCovered
from malta_compliance.vat import categories, oss, oss_rules, place
from malta_compliance.vat.oss_rules import (
	BANK_DETAILS,
	BILLING_ADDRESS,
	BY_CUSTOMER,
	BY_THIRD_PARTY,
	GOODS,
	IP_ADDRESS,
	MALTA,
	OUTSIDE_EU,
	SERVICES,
	TBE,
)
from malta_compliance.vat.place import Evidence, Line, Seller, UnknownCountry

_numbers = iter(range(1, 100000))


def line(on: str, net: int, country: str = "DE", kind: str = TBE, business: bool = False, **kwargs) -> Line:
	return Line(f"SINV-{next(_numbers):05d}", date.fromisoformat(on), kind, net, country, business, **kwargs)


def euros(amount: int) -> int:
	return amount * 100


class TestRules(unittest.TestCase):
	def test_member_states_by_date(self):
		self.assertTrue(oss_rules.is_member_state("DE", date(2026, 1, 1)))
		self.assertFalse(oss_rules.is_member_state(MALTA, date(2026, 1, 1)))
		self.assertFalse(oss_rules.is_member_state("HR", date(2013, 6, 30)))
		self.assertTrue(oss_rules.is_member_state("HR", date(2013, 7, 1)))
		self.assertTrue(oss_rules.is_member_state("GB", date(2020, 12, 31)))
		self.assertFalse(oss_rules.is_member_state("GB", date(2021, 1, 1)))
		self.assertFalse(oss_rules.is_member_state("CH", date(2026, 1, 1)))
		self.assertEqual(oss_rules.vat_code("GR"), "EL")
		self.assertEqual(oss_rules.vat_code("DE"), "DE")

	def test_versions(self):
		self.assertEqual(oss_rules.tbe_rule(date(2014, 12, 31)).consumer_eu, oss_rules.SUPPLIER)
		self.assertFalse(oss_rules.tbe_rule(date(2015, 1, 1)).threshold)
		self.assertTrue(oss_rules.tbe_rule(date(2019, 1, 1)).threshold)
		with self.assertRaises(NotCovered):
			oss_rules.tbe_rule(date(2009, 12, 31))
		self.assertIsNone(oss_rules.threshold(date(2018, 12, 31)))
		self.assertFalse(oss_rules.threshold(date(2021, 6, 30)).goods)
		self.assertTrue(oss_rules.threshold(date(2021, 7, 1)).goods)
		self.assertFalse(oss_rules.threshold(date(2026, 12, 31)).registration_is_option)
		self.assertTrue(oss_rules.threshold(date(2027, 1, 1)).registration_is_option)
		self.assertEqual(oss_rules.scheme(date(2021, 6, 30)).name, "Mini One Stop Shop")
		self.assertEqual(oss_rules.scheme(date(2021, 7, 1)).name, "One Stop Shop")
		with self.assertRaises(NotCovered):
			oss_rules.scheme(date(2014, 12, 31))
		self.assertIsNone(oss_rules.evidence_rule(date(2014, 12, 31)))
		self.assertIsNone(oss_rules.evidence_rule(date(2018, 12, 31)).single_item_limit)
		self.assertEqual(oss_rules.evidence_rule(date(2019, 1, 1)).single_item_limit, 100000)

	def test_due_dates(self):
		self.assertEqual(oss_rules.due_date(2020, 4), date(2021, 1, 20))
		self.assertEqual(oss_rules.due_date(2021, 2), date(2021, 7, 20))
		self.assertEqual(oss_rules.due_date(2021, 3), date(2021, 10, 31))
		self.assertEqual(oss_rules.due_date(2026, 4), date(2027, 1, 31))
		self.assertEqual(oss_rules.due_date(2026, 1), date(2026, 4, 30))
		self.assertEqual(oss_rules.correction_deadline(2023, 1), date(2026, 4, 30))
		self.assertEqual(oss_rules.quarter(date(2026, 9, 30)), (2026, 3))
		self.assertEqual(oss_rules.quarter_bounds(2026, 4), (date(2026, 10, 1), date(2026, 12, 31)))
		self.assertEqual(oss_rules.quarter_label(2026, 3), "Q3.2026")

	def test_option_dates(self):
		self.assertEqual(oss_rules.option_earliest(date(2026, 11, 29)), date(2026, 12, 29))
		self.assertEqual(oss_rules.option_last_binding_day(date(2026, 4, 1)), date(2027, 12, 31))

	def test_review_warning(self):
		self.assertIsNone(oss_rules.review_warning(oss_rules.REVIEWED_UP_TO))
		self.assertIn(str(oss_rules.REVIEWED_UP_TO), oss_rules.review_warning(oss_rules.REVIEWED_UP_TO + 1))


class TestPlaceOfSupply(unittest.TestCase):
	def test_consumer_in_other_state_by_period(self):
		for on, where in (("2014-06-01", MALTA), ("2016-06-01", "DE"), ("2020-06-01", MALTA)):
			sale = line(on, euros(50))
			found = Seller([sale]).place(sale)
			self.assertEqual(found.where, where, on)
			self.assertEqual(found.consumer_abroad, where == "DE")

	def test_business_consumer_outside_and_unknown(self):
		business = line("2026-03-01", euros(100), business=True)
		self.assertTrue(Seller([business]).place(business).reverse_charge)
		domestic = line("2026-03-01", euros(100), country=MALTA, business=True)
		self.assertEqual(Seller([domestic]).place(domestic).where, MALTA)
		consumer_malta = line("2026-03-01", euros(100), country=MALTA)
		self.assertEqual(Seller([consumer_malta]).place(consumer_malta).where, MALTA)
		outside = line("2026-03-01", euros(100), country="US")
		self.assertEqual(Seller([outside]).place(outside).where, OUTSIDE_EU)
		unknown = line("2026-03-01", euros(100), country="")
		with self.assertRaises(UnknownCountry):
			Seller([unknown]).place(unknown)
		with self.assertRaises(NotCovered):
			early = line("2009-06-01", euros(100))
			Seller([early]).place(early)

	def test_other_kinds_by_the_general_rules(self):
		# Third Schedule, Part Two, item 2(b) and Part One, item 1(a); tests/test_place_of_supply.py has the others.
		service = line("2026-03-01", euros(100), kind=SERVICES)
		goods = line("2026-03-01", euros(100), kind=GOODS)
		self.assertEqual(Seller([service]).place(service).where, MALTA)
		self.assertEqual(Seller([goods]).place(goods).where, MALTA)

	def test_threshold_crossed_during_the_year(self):
		first = line("2026-02-01", euros(6000))
		crossing = line("2026-05-01", euros(4001), country="FR")
		later = line("2026-06-01", euros(10), country="NL")
		malta_customer = line("2026-03-01", euros(50000), country=MALTA)
		seller = Seller([first, crossing, later, malta_customer])
		self.assertEqual(seller.place(first).where, MALTA)
		self.assertEqual(seller.place(crossing).where, "FR")
		self.assertEqual(seller.place(later).where, "NL")
		state = seller.year(2026)
		self.assertIs(state.crossing, crossing)
		self.assertEqual(state.total, euros(10011))
		self.assertFalse(state.preceding_exceeded)

	def test_threshold_not_exceeded_at_the_amount(self):
		sale = line("2026-02-01", euros(10000))
		self.assertEqual(Seller([sale]).place(sale).where, MALTA)

	def test_credit_notes_reduce_the_total_and_take_the_place_of_the_invoice(self):
		invoice = line("2026-02-01", euros(9000))
		credit = line("2026-03-01", -euros(2000), against=invoice.invoice)
		later = line("2026-04-01", euros(2500), country="FR")
		seller = Seller([invoice, credit, later])
		self.assertEqual(seller.place(later).where, MALTA)
		self.assertEqual(seller.place(credit).where, MALTA)
		self.assertEqual(seller.year(2026).total, euros(9500))

	def test_preceding_year_exceeded(self):
		last_year = line("2025-11-01", euros(10001))
		sale = line("2026-01-02", euros(10))
		self.assertEqual(Seller([last_year, sale]).place(sale).where, "DE")

	def test_option_and_registration(self):
		sale = line("2026-05-01", euros(10))
		self.assertEqual(Seller([sale], options=[(date(2026, 4, 1), None)]).place(sale).where, "DE")
		self.assertEqual(Seller([sale], registrations=[(date(2026, 4, 1), None)]).place(sale).where, MALTA)
		later = line("2027-02-01", euros(10))
		self.assertEqual(Seller([later], registrations=[(date(2026, 4, 1), None)]).place(later).where, "DE")

	def test_distance_sales_of_goods(self):
		goods = line("2026-03-01", euros(6000), kind=GOODS, dispatched=True)
		service = line("2026-04-01", euros(4500), country="FR")
		seller = Seller([goods, service])
		self.assertEqual(seller.place(goods).where, MALTA)
		self.assertEqual(seller.place(service).where, "FR")
		early = line("2021-06-30", euros(10), kind=GOODS, dispatched=True)
		with self.assertRaises(NotCovered):
			Seller([early]).place(early)

	def test_goods_count_from_july_2021(self):
		goods = line("2021-03-01", euros(9000), kind=GOODS, dispatched=True)
		service = line("2021-05-01", euros(2000))
		late = line("2021-08-01", euros(10), country="FR")
		seller = Seller([goods, service, late])
		self.assertEqual(seller.place(service).where, MALTA)
		self.assertEqual(seller.place(late).where, "FR")

	def test_line_outside_the_seller(self):
		seller = Seller([line("2026-02-01", euros(9990))])
		self.assertEqual(seller.place(line("2026-03-01", euros(20))).where, "DE")
		self.assertEqual(seller.place(line("2026-03-01", euros(10))).where, MALTA)


class TestEvidence(unittest.TestCase):
	def test_two_items(self):
		sale = line("2026-03-01", euros(50))
		items = [Evidence(BILLING_ADDRESS, "DE", BY_CUSTOMER), Evidence(IP_ADDRESS, "DE", BY_CUSTOMER)]
		self.assertTrue(place.evidence_check(Seller([sale]), sale, items)[0])

	def test_one_item_from_a_third_party(self):
		sale = line("2026-03-01", euros(50))
		third = [Evidence(BANK_DETAILS, "DE", BY_THIRD_PARTY)]
		self.assertTrue(place.evidence_check(Seller([sale]), sale, third)[0])
		customer = [Evidence(BILLING_ADDRESS, "DE", BY_CUSTOMER)]
		self.assertFalse(place.evidence_check(Seller([sale]), sale, customer)[0])
		early = line("2018-03-01", euros(50))
		self.assertFalse(place.evidence_check(Seller([early]), early, third)[0])

	def test_limit_of_the_single_item(self):
		big = line("2026-02-01", euros(100001), country=MALTA)
		sale = line("2026-03-01", euros(50))
		third = [Evidence(BANK_DETAILS, "DE", BY_THIRD_PARTY)]
		self.assertFalse(place.evidence_check(Seller([big, sale]), sale, third)[0])

	def test_contradiction_and_before_the_rules(self):
		sale = line("2026-03-01", euros(50))
		items = [
			Evidence(BILLING_ADDRESS, "DE", BY_CUSTOMER),
			Evidence(IP_ADDRESS, "DE", BY_CUSTOMER),
			Evidence(BANK_DETAILS, "AT", BY_THIRD_PARTY),
		]
		ok, reason = place.evidence_check(Seller([sale]), sale, items)
		self.assertFalse(ok)
		self.assertIn("AT", reason)
		early = line("2014-03-01", euros(50))
		self.assertTrue(place.evidence_check(Seller([early]), early, [])[0])


RATES = [
	oss.Rate("DE", date(2007, 1, 1), None, 19.0, (7.0,)),
	oss.Rate("FR", date(2014, 1, 1), None, 20.0, (5.5, 10.0)),
	oss.Rate("NL", date(2019, 1, 1), None, 21.0, (9.0,)),
]


def sale(on: str, state: str, net: int, vat: int, **kwargs) -> oss.Sale:
	return oss.Sale(
		"Sales Invoice",
		kwargs.pop("name", None) or f"SINV-{next(_numbers):05d}",
		date.fromisoformat(on),
		"Customer",
		"VAT Box 2 Services Union scheme",
		kwargs.pop("part", oss.SERVICES),
		state,
		net,
		vat,
		**kwargs,
	)


class TestReturn(unittest.TestCase):
	def test_supplies_by_state_and_rate(self):
		sales = [
			sale("2026-07-10", "DE", 10000, 1900),
			sale("2026-08-10", "DE", 5000, 950),
			sale("2026-08-11", "FR", 2000, 110),
			sale("2026-10-01", "DE", 9999, 1900),
		]
		result = oss.compute(sales, RATES, 2026, 3)
		self.assertEqual(result.supplies[(oss.SERVICES, "DE", oss.STANDARD, 19.0)], [15000, 2850])
		self.assertEqual(result.supplies[(oss.SERVICES, "FR", oss.REDUCED, 5.5)], [2000, 110])
		self.assertEqual(result.balances, {"DE": 2850, "FR": 110})
		self.assertEqual(result.total, 2960)
		self.assertEqual(result.due, date(2026, 10, 31))
		self.assertEqual(len(result.counted), 3)

	def test_rounding_of_prices_with_vat(self):
		result = oss.compute([sale("2026-07-10", "DE", 5798, 1102)], RATES, 2026, 3)
		self.assertIn((oss.SERVICES, "DE", oss.STANDARD, 19.0), result.supplies)

	def test_unknown_rate_and_wrong_states(self):
		result = oss.compute(
			[
				sale("2026-07-10", "DE", 10000, 1800),
				sale("2026-07-11", MALTA, 10000, 1800),
				sale("2026-07-12", "", 10000, 1800),
			],
			RATES,
			2026,
			3,
		)
		self.assertIn((oss.SERVICES, "DE", "", 18.0), result.supplies)
		self.assertEqual(len(result.notes), 3)

	def test_corrections_of_earlier_quarters(self):
		original = date(2026, 5, 2)
		credit = sale("2026-07-20", "DE", -1000, -190, against="SINV-X", against_date=original)
		result = oss.compute([sale("2026-07-10", "DE", 500, 95), credit], RATES, 2026, 3)
		self.assertEqual(result.corrections, {(2026, 2, "DE"): -190})
		self.assertEqual(result.balances, {"DE": -95})
		self.assertEqual(result.total, 0)
		self.assertEqual(result.refunds, {"DE": 95})

	def test_correction_of_a_sale_on_the_first_day_of_the_quarter(self):
		credit = sale("2026-07-20", "DE", -1000, -190, against="SINV-X", against_date=date(2026, 7, 1))
		result = oss.compute([sale("2026-07-10", "DE", 5000, 950), credit], RATES, 2026, 3)
		self.assertEqual(result.supplies, {(oss.SERVICES, "DE", oss.STANDARD, 19.0): [4000, 760]})
		self.assertEqual(result.corrections, {})

	def test_correction_in_the_return_due_on_the_last_day_of_the_three_years(self):
		"""The return of 2023 Q3 was due on 2023-10-31; the return of 2026 Q3, due on 2026-10-31, holds its correction,
		the next return does not."""
		for posted, quarter, late in (("2026-09-30", 3, False), ("2026-10-01", 4, True)):
			credit = sale(posted, "DE", -1000, -190, against="SINV-X", against_date=date(2023, 9, 30))
			result = oss.compute([credit], RATES, 2026, quarter)
			self.assertEqual(result.late, [credit] if late else [], posted)
			self.assertEqual(result.corrections, {} if late else {(2023, 3, "DE"): -190}, posted)

	def test_amendments_of_the_mini_one_stop_shop_and_late_corrections(self):
		moss = sale("2021-08-01", "DE", -1000, -190, against="SINV-A", against_date=date(2021, 5, 1))
		late = sale("2026-07-20", "FR", -1000, -200, against="SINV-B", against_date=date(2023, 2, 1))
		result = oss.compute([moss], RATES, 2021, 3)
		self.assertEqual(result.amendments, [(moss, (2021, 2))])
		result = oss.compute([late], RATES, 2026, 3)
		self.assertEqual(result.late, [late])
		self.assertEqual(result.corrections, {})

	def test_debit_note_for_an_earlier_quarter(self):
		raised = sale("2026-07-20", "DE", 1000, 190, against="SINV-X", against_date=date(2026, 5, 2))
		result = oss.compute([raised], RATES, 2026, 3)
		self.assertEqual((result.supplies, result.corrections), ({}, {(2026, 2, "DE"): 190}))
		self.assertEqual(result.total, 190)

	def test_rate_of_a_correction_by_the_date_of_its_original(self):
		rates = [
			oss.Rate("DE", date(2007, 1, 1), date(2026, 7, 31), 19.0),
			oss.Rate("DE", date(2026, 8, 1), None, 21.0),
		]
		original = sale("2026-07-10", "DE", 10000, 1900)
		credit = sale("2026-08-10", "DE", -4000, -760, against=original.name, against_date=date(2026, 7, 10))
		result = oss.compute([original, credit], rates, 2026, 3)
		self.assertEqual(result.supplies, {(oss.SERVICES, "DE", oss.STANDARD, 19.0): [6000, 1140]})
		self.assertEqual(result.notes, [])
		later = oss.compute([sale("2026-08-10", "DE", 4000, 760)], rates, 2026, 3)
		self.assertIn("matches no rate of DE on 2026-08-10", later.notes[0])

	def test_places_outside_the_scheme(self):
		result = oss.compute(
			[
				sale("2026-07-10", MALTA, 100, 18, name="SINV-A"),
				sale("2026-07-10", MALTA, 200, 36, name="SINV-A"),
				sale("2026-07-11", OUTSIDE_EU, 100, 0, name="SINV-B"),
			],
			RATES,
			2026,
			3,
		)
		self.assertEqual((result.counted, result.supplies), ([], {}))
		first, second = result.notes
		self.assertIn("SINV-A: a supply taking place in Malta is declared in the VAT return", first)
		self.assertIn("SINV-B: a supply taking place outside the EU", second)

	def test_place_not_decided(self):
		counted = sale("2026-07-10", "DE", 100, 19, name="SINV-A", undecided="SINV-A: part of a chain")
		without = sale("2026-07-11", "", 100, 19, name="SINV-B", undecided="country unknown")
		result = oss.compute([counted, without], RATES, 2026, 3)
		self.assertEqual(result.counted, [counted])
		self.assertEqual(
			result.notes,
			[
				"SINV-A: place of supply not decided (part of a chain); taken from the customer's country, DE.",
				"SINV-B: place of supply not decided (country unknown); taken from the customer's country.",
				"SINV-B: no Member State of consumption (customer country); not counted.",
			],
		)

	def test_sale_of_amount_0(self):
		"""A sale with a net amount and a VAT of 0 is left out without a note; one with a net amount or a VAT is counted."""
		free = sale("2026-07-10", "IT", 0, 0, undecided="part of a chain")
		corrected = sale("2026-07-10", "FR", 0, 0, against="SINV-X", against_date=date(2026, 5, 2))
		result = oss.compute([free, corrected], RATES, 2026, 3)
		self.assertEqual((result.supplies, result.corrections, result.counted), ({}, {}, []))
		self.assertEqual((result.notes, result.balances), ([], {}))
		exempt, only_vat = sale("2026-07-10", "DE", 500, 0), sale("2026-07-11", "DE", 0, 95)
		result = oss.compute([exempt, only_vat], RATES, 2026, 3)
		self.assertEqual(result.counted, [exempt, only_vat])
		self.assertEqual(len(result.notes), 2)

	def test_note_of_a_sale(self):
		noted = sale(
			"2026-07-10", "DE", 100, 19, name="SINV-A", note="the possible rows are goods and services"
		)
		result = oss.compute([noted], RATES, 2026, 3)
		self.assertEqual(result.notes, ["SINV-A: the possible rows are goods and services."])
		self.assertEqual(result.counted, [noted])

	def test_goods_in_the_mini_one_stop_shop(self):
		result = oss.compute([sale("2020-03-01", "DE", 1000, 160, part=oss.GOODS)], RATES, 2020, 1)
		self.assertEqual(result.supplies, {})
		self.assertEqual(result.scheme.name, "Mini One Stop Shop")
		self.assertEqual(result.due, date(2020, 4, 20))

	def test_before_the_scheme(self):
		with self.assertRaises(NotCovered):
			oss.compute([], RATES, 2014, 4)


class TestCategories(unittest.TestCase):
	def test_union_scheme_categories(self):
		titles = {title for title, *_ in categories.CATEGORIES} | {c.title for c in categories.ARTICLE_11}
		for title, part in categories.UNION_SCHEME.items():
			self.assertIn(title, titles)
			self.assertIn(part, (oss.SERVICES, oss.GOODS))
		for title, _direction, targets, rows in categories.CATEGORIES:
			if title in categories.UNION_SCHEME:
				self.assertEqual(targets, (("2", None, categories.BASE),))
				self.assertEqual(rows, ((categories.UNION, 0, "Add"),))
		for category in categories.ARTICLE_11:
			self.assertEqual(category.union_scheme, category.title in categories.UNION_SCHEME)
			if category.union_scheme:
				self.assertEqual(category.turnover, categories.TURNOVER_OUTSIDE)


if __name__ == "__main__":
	unittest.main()
