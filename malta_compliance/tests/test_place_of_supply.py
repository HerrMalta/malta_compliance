"""Tests of the place of supply of goods and services under the Third Schedule to the VAT Act, with the periods of
each rule, the exemptions of exports and intra-Community supplies, the options for goods and services and the tax
categories of each place (docs/place-of-supply.md). All figures are invented. The modules under test import no
Frappe, so the tests also run without a site.

Run: bench --site <test site> run-tests --module malta_compliance.tests.test_place_of_supply
  or: python -m unittest malta_compliance.tests.test_place_of_supply
"""

import unittest
from dataclasses import replace
from datetime import date, timedelta
from itertools import pairwise

from malta_compliance.tax.rules import NotCovered
from malta_compliance.vat import oss_rules, place
from malta_compliance.vat.oss_rules import (
	ACTIVITY,
	ADMISSION,
	ANCILLARY_TRANSPORT,
	BOAT_HIRE,
	CONSULTANCY,
	CUSTOMER,
	EXCISE,
	GOODS,
	GOODS_TRANSPORT,
	GOODS_TRANSPORT_ACROSS,
	IMMOVABLE,
	INTERMEDIARY,
	INTRA_TRANSPORT,
	LONG_HIRE,
	MALTA,
	MARGIN,
	MOVABLE_WORK,
	NETWORK,
	NETWORK_ACCESS,
	NEW_MEANS,
	ON_BOARD,
	ON_BOARD_GOODS,
	OUTSIDE_EU,
	PASSENGERS,
	PASSENGERS_ACROSS,
	RESTAURANT,
	SERVICES,
	SHORT_HIRE,
	SUPPLIER,
	TBE,
	WITH_CREDIT,
	WITHOUT_CREDIT,
)
from malta_compliance.vat.place import Line, MissingFact, Seller, UnknownCountry

_numbers = iter(range(1, 100000))


def line(
	on: str, kind: str = SERVICES, country: str = "DE", business: bool = False, net: int = 10000, **kwargs
):
	return Line(f"SINV-{next(_numbers):05d}", date.fromisoformat(on), kind, net, country, business, **kwargs)


def found(sale: Line, **seller):
	return Seller([sale], **seller).place(sale)


# Every version of oss_rules.SOURCES as (first day, last day, source), written out so that a changed day or text of the
# register fails a test.
_P1 = "VAT Act, Third Schedule, Part One"
_P2 = "VAT Act, Third Schedule, Part Two"
SOURCE_TABLE = {
	oss_rules.GOODS_AT_HANDOVER: (("2010-01-01", None, f"{_P1}, item 1(a)"),),
	oss_rules.GOODS_TRANSPORTED: (("2010-01-01", None, f"{_P1}, item 1(b)"),),
	oss_rules.GOODS_CHAIN: (
		("2010-01-01", "2019-12-31", f"{_P1}, item 1(b) (L.N. 133 of 2009); no rule on chains of supplies"),
		("2020-01-01", "2021-06-30", f"{_P1}, item 1(d) (L.N. 250 of 2019)"),
		("2021-07-01", None, f"{_P1}, item 1(b), provisos (L.N. 220 of 2020)"),
	),
	oss_rules.GOODS_IMPORTED: (("2010-01-01", None, f"{_P1}, item 1(c)"),),
	oss_rules.GOODS_INSTALLED: (("2010-01-01", None, f"{_P1}, item 2"),),
	oss_rules.GOODS_ON_BOARD: (("2010-01-01", None, f"{_P1}, item 3"),),
	oss_rules.DISTANCE_SALE: (
		("2010-01-01", "2021-06-30", f"{_P1}, item 4(2) (L.N. 133 of 2009)"),
		("2021-07-01", None, f"{_P1}, item 4(3)(a) and (5) (L.N. 220 of 2020)"),
	),
	oss_rules.DISTANCE_MARGIN: (
		("2010-01-01", "2021-06-30", f"{_P1}, items 1(b) and 4(1)(a)(iii) (L.N. 133 of 2009)"),
		("2021-07-01", None, f"{_P1}, items 1(b) and 4(4) (L.N. 220 of 2020)"),
	),
	oss_rules.GOODS_NETWORK: (
		("2010-01-01", "2010-12-31", f"{_P1}, item 1 (L.N. 133 of 2009); no rule on networks"),
		("2011-01-01", None, f"{_P1}, item 5 (L.N. 533 of 2010)"),
	),
	oss_rules.SERVICE_BUSINESS: (
		("2010-01-01", "2021-06-30", f"{_P2}, item 2(1) (L.N. 133 of 2009)"),
		("2021-07-01", None, f"{_P2}, item 2(a) (L.N. 220 of 2020)"),
	),
	oss_rules.SERVICE_CONSUMER: (
		("2010-01-01", "2021-06-30", f"{_P2}, item 2(2) (L.N. 133 of 2009)"),
		("2021-07-01", None, f"{_P2}, item 2(b) (L.N. 220 of 2020)"),
	),
	INTERMEDIARY: (("2010-01-01", None, f"{_P2}, item 3"),),
	IMMOVABLE: (("2010-01-01", None, f"{_P2}, item 4"),),
	PASSENGERS: (("2010-01-01", None, f"{_P2}, item 5(1)"),),
	PASSENGERS_ACROSS: (("2010-01-01", None, f"{_P2}, item 5(1)"),),
	GOODS_TRANSPORT: (("2010-01-01", None, f"{_P2}, item 5(2)"),),
	GOODS_TRANSPORT_ACROSS: (("2010-01-01", None, f"{_P2}, item 5(2)"),),
	INTRA_TRANSPORT: (("2010-01-01", None, f"{_P2}, item 5(3)"),),
	oss_rules.EVENT_BUSINESS: (
		("2010-01-01", "2010-12-31", f"{_P2}, item 6(1) (L.N. 133 of 2009)"),
		("2011-01-01", "2024-12-31", f"{_P2}, item 6(1) (L.N. 133 of 2009 reg. 3)"),
		("2025-01-01", None, f"{_P2}, item 6(1) (L.N. 344 of 2024)"),
	),
	oss_rules.EVENT_CONSUMER: (
		("2010-01-01", "2010-12-31", f"{_P2}, item 6(1) (L.N. 133 of 2009)"),
		("2011-01-01", "2024-12-31", f"{_P2}, item 6(2)(a) (L.N. 133 of 2009 reg. 3)"),
		("2025-01-01", None, f"{_P2}, item 6(2)(a) (L.N. 344 of 2024)"),
	),
	oss_rules.EVENT_STREAMED: (("2025-01-01", None, f"{_P2}, item 6(2)(a), proviso (L.N. 344 of 2024)"),),
	oss_rules.ANCILLARY_CONSUMER: (
		("2010-01-01", "2010-12-31", f"{_P2}, item 6(2)(a) (L.N. 133 of 2009)"),
		("2011-01-01", "2024-12-31", f"{_P2}, item 6(2)(b)(i) (L.N. 133 of 2009 reg. 3)"),
		("2025-01-01", None, f"{_P2}, item 6(2)(b)(i) (L.N. 344 of 2024)"),
	),
	oss_rules.WORK_CONSUMER: (
		("2010-01-01", "2010-12-31", f"{_P2}, item 6(2)(b) (L.N. 133 of 2009)"),
		("2011-01-01", "2024-12-31", f"{_P2}, item 6(2)(b)(ii) (L.N. 133 of 2009 reg. 3)"),
		("2025-01-01", None, f"{_P2}, item 6(2)(b)(ii) (L.N. 344 of 2024)"),
	),
	RESTAURANT: (("2010-01-01", None, f"{_P2}, item 7"),),
	ON_BOARD: (("2010-01-01", None, f"{_P2}, item 9"),),
	SHORT_HIRE: (("2010-01-01", None, f"{_P2}, item 8(1)"),),
	oss_rules.HIRE_CONSUMER: (("2013-01-01", None, f"{_P2}, item 8(2) (L.N. 133 of 2009 reg. 4)"),),
	oss_rules.BOAT_CONSUMER: (
		("2013-01-01", None, f"{_P2}, item 8(2), second paragraph (L.N. 133 of 2009 reg. 4)"),
	),
	oss_rules.RIGHTS: (("2010-01-01", None, f"{_P2}, item 11(a)"),),
	oss_rules.ADVERTISING: (("2010-01-01", None, f"{_P2}, item 11(b)"),),
	CONSULTANCY: (("2010-01-01", None, f"{_P2}, item 11(c)"),),
	oss_rules.REFRAIN: (("2010-01-01", None, f"{_P2}, item 11(d)"),),
	oss_rules.FINANCE: (("2010-01-01", None, f"{_P2}, item 11(e)"),),
	oss_rules.STAFF: (("2010-01-01", None, f"{_P2}, item 11(f)"),),
	oss_rules.MOVABLE_HIRE: (("2010-01-01", None, f"{_P2}, item 11(g)"),),
	NETWORK_ACCESS: (
		("2010-01-01", "2010-12-31", f"{_P2}, item 11(h) (L.N. 133 of 2009)"),
		("2011-01-01", None, f"{_P2}, item 11(h) (L.N. 533 of 2010)"),
	),
	oss_rules.EXPORT_BY_SELLER: (("2010-01-01", None, "VAT Act, Fifth Schedule, Part One, item 1(1)"),),
	oss_rules.EXPORT_BY_PURCHASER: (("2010-01-01", None, "VAT Act, Fifth Schedule, Part One, item 1(2)"),),
	oss_rules.INTRA_SUPPLY: (("2010-01-01", None, "VAT Act, Fifth Schedule, Part One, item 3(1)"),),
	oss_rules.INTRA_NEW_MEANS: (("2010-01-01", None, "VAT Act, Fifth Schedule, Part One, item 3(2)"),),
}


def day(text: str) -> date:
	return date.fromisoformat(text)


class TestRegister(unittest.TestCase):
	def test_versions_follow_each_other(self):
		for key, versions in oss_rules.SOURCES.items():
			for (_first, last, _text), (following, _end, _next) in pairwise(versions):
				self.assertEqual(last + timedelta(days=1), following, key)
			self.assertIsNone(versions[-1][1], key)

	def test_sources_by_date(self):
		self.assertIn("2(1)", oss_rules.source(oss_rules.SERVICE_BUSINESS, date(2021, 6, 30)))
		self.assertIn(
			"2(a) (L.N. 220 of 2020)", oss_rules.source(oss_rules.SERVICE_BUSINESS, date(2021, 7, 1))
		)
		self.assertIn("6(1) (L.N. 133 of 2009)", oss_rules.source(oss_rules.EVENT_CONSUMER, date(2010, 6, 1)))
		self.assertIn(
			"6(2)(a) (L.N. 133 of 2009 reg. 3)", oss_rules.source(oss_rules.EVENT_CONSUMER, date(2011, 1, 1))
		)
		self.assertIn("L.N. 344 of 2024", oss_rules.source(oss_rules.EVENT_CONSUMER, date(2025, 1, 1)))
		self.assertIn("L.N. 533 of 2010", oss_rules.source(NETWORK_ACCESS, date(2011, 1, 1)))
		with self.assertRaises(NotCovered):
			oss_rules.source(oss_rules.HIRE_CONSUMER, date(2012, 12, 31))
		with self.assertRaises(NotCovered):
			oss_rules.source(oss_rules.EVENT_STREAMED, date(2024, 12, 31))

	def test_every_source_on_its_first_and_last_day(self):
		self.assertEqual(set(SOURCE_TABLE), set(oss_rules.SOURCES))
		for key, versions in SOURCE_TABLE.items():
			for first, last, text in versions:
				self.assertEqual(oss_rules.source(key, day(first)), text, (key, first))
				if last:
					self.assertEqual(oss_rules.source(key, day(last)), text, (key, last))
			with self.assertRaises(NotCovered):
				oss_rules.source(key, day(versions[0][0]) - timedelta(days=1))

	def test_electronic_services_by_period(self):
		with self.assertRaises(NotCovered):
			oss_rules.tbe_rule(day("2009-12-31"))
		expected = (
			("2010-01-01", "2014-12-31", SUPPLIER, False, "items 2(2) and 11(i) to (k) (L.N. 133 of 2009)"),
			("2015-01-01", "2018-12-31", CUSTOMER, False, "item 10 (L.N. 133 of 2009 reg. 5)"),
			("2019-01-01", "2021-06-30", CUSTOMER, True, "item 10(1) to (4) (L.N. 297 of 2018)"),
			("2021-07-01", "2026-12-31", CUSTOMER, True, "item 10(1) to (4) (L.N. 220 of 2020)"),
		)
		for first, last, consumer_eu, threshold, text in expected:
			for on in (first, last):
				rule = oss_rules.tbe_rule(day(on))
				self.assertEqual(
					(rule.consumer_eu, rule.threshold, rule.source),
					(consumer_eu, threshold, f"{_P2}, {text}"),
					on,
				)

	def test_versioned_rules_follow_each_other(self):
		for versions in (
			oss_rules.TBE_RULES,
			oss_rules.THRESHOLDS,
			oss_rules.SCHEMES,
			oss_rules.EVIDENCE_RULES,
		):
			for earlier, later in pairwise(versions):
				self.assertEqual(earlier.last + timedelta(days=1), later.first, later)
			self.assertIsNone(versions[-1].last)

	def test_sources_of_thresholds_options_evidence_and_schemes(self):
		regulation = "Council Implementing Regulation (EU) No 282/2011, art. 24b(d) and 24f"
		self.assertEqual(
			[version.source for version in oss_rules.THRESHOLDS],
			[
				f"{_P2}, item 10(2) to (4) (L.N. 297 of 2018)",
				f"{_P2}, item 10(2) to (4); Part One, item 4(5) (L.N. 220 of 2020)",
				"Directive 2006/112/EC art. 59c(3) as amended by Directive (EU) 2025/516; Maltese text not yet "
				"published (VAT Act consolidated 2026-10-01)",
			],
		)
		self.assertEqual(oss_rules.OPTION_SOURCE, f"{_P2}, item 10(4); Part One, item 4(5)(c)")
		self.assertEqual(
			oss_rules.SEPARATE_OPTIONS_SOURCE,
			f"{_P1}, item 4(5)(c); Part Two, item 10(4) (Act IX of 2025 art. 73)",
		)
		self.assertEqual(oss_rules.EVIDENCE_SOURCE, regulation)
		self.assertEqual(
			[version.source for version in oss_rules.EVIDENCE_RULES],
			[
				f"{regulation} (Regulation (EU) No 1042/2013)",
				f"{regulation}, second and third paragraphs of art. 24b (Regulation (EU) 2017/2459)",
			],
		)
		self.assertEqual(
			[version.source for version in oss_rules.SCHEMES],
			[
				"Directive 2006/112/EC art. 369a to 369k as in force from 2015-01-01 (art. 369f: within 20 days); "
				"Regulation (EU) No 282/2011 art. 61",
				"VAT Act, Fourteenth Schedule, Part Seven, Section 3, items 6 to 11 (L.N. 226 of 2020); "
				"Regulation (EU) No 282/2011 art. 61",
			],
		)

	def test_thresholds_schemes_and_evidence_by_period(self):
		self.assertIsNone(oss_rules.threshold(day("2018-12-31")))
		for on, goods, by_registration in (
			("2019-01-01", False, False),
			("2021-06-30", False, False),
			("2021-07-01", True, False),
			("2026-12-31", True, False),
			("2027-01-01", True, True),
		):
			version = oss_rules.threshold(day(on))
			self.assertEqual((version.goods, version.registration_is_option), (goods, by_registration), on)
		with self.assertRaises(NotCovered):
			oss_rules.scheme(day("2014-12-31"))
		for on, name in (
			("2015-01-01", "Mini One Stop Shop"),
			("2021-06-30", "Mini One Stop Shop"),
			("2021-07-01", "One Stop Shop"),
		):
			self.assertEqual(oss_rules.scheme(day(on)).name, name, on)
		self.assertIsNone(oss_rules.evidence_rule(day("2014-12-31")))
		for on, limit in (("2015-01-01", None), ("2018-12-31", None), ("2019-01-01", 100000)):
			self.assertEqual(oss_rules.evidence_rule(day(on)).single_item_limit, limit, on)

	def test_vat_number_state(self):
		self.assertEqual(oss_rules.vat_number_state("EL123456789"), "GR")
		self.assertEqual(oss_rules.vat_number_state("de999999999"), "DE")
		self.assertEqual(oss_rules.vat_number_state("MT12345678"), MALTA)
		self.assertEqual(oss_rules.vat_number_state("CHE-123.456.789"), "")

	def test_scheme_covers(self):
		self.assertTrue(oss_rules.scheme_covers(TBE, date(2016, 1, 1)))
		self.assertFalse(oss_rules.scheme_covers(SERVICES, date(2021, 6, 30)))
		self.assertTrue(oss_rules.scheme_covers(SERVICES, date(2021, 7, 1)))
		self.assertFalse(oss_rules.scheme_covers(GOODS, date(2021, 6, 30)))
		self.assertFalse(oss_rules.scheme_covers(TBE, date(2014, 12, 31)))


class TestGoods(unittest.TestCase):
	def test_not_transported(self):
		self.assertEqual(
			found(line("2026-03-01", GOODS)).source, "VAT Act, Third Schedule, Part One, item 1(a)"
		)
		abroad = found(line("2026-03-01", GOODS, place_country="DE"))
		self.assertEqual((abroad.where, abroad.consumer_abroad), ("DE", False))
		self.assertEqual(found(line("2026-03-01", GOODS, place_country="US")).where, OUTSIDE_EU)

	def test_exports(self):
		by_seller = found(line("2026-03-01", GOODS, country="US", dispatched=True))
		self.assertEqual((by_seller.where, by_seller.exemption), (MALTA, WITH_CREDIT))
		self.assertIn("Part One, item 1(1)", by_seller.exemption_source)
		by_purchaser = found(line("2026-03-01", GOODS, country="US", transport_end="US"))
		self.assertIn("Part One, item 1(2)", by_purchaser.exemption_source)
		resident = found(line("2026-03-01", GOODS, country=MALTA, transport_end="US"))
		self.assertEqual((resident.where, resident.exemption), (MALTA, ""))
		with self.assertRaises(UnknownCountry):
			found(line("2026-03-01", GOODS, country="", transport_end="US"))

	def test_intra_community_supplies(self):
		supply = found(line("2026-03-01", GOODS, business=True, dispatched=True))
		self.assertTrue(supply.intra_community)
		self.assertIn("item 3(1)", supply.exemption_source)
		collected = found(line("2026-03-01", GOODS, business=True, transport_end="DE"))
		self.assertTrue(collected.intra_community)
		maltese_number = found(line("2026-03-01", GOODS, business=True, dispatched=True, vat_country=MALTA))
		self.assertFalse(maltese_number.intra_community)
		self.assertEqual(maltese_number.where, MALTA)
		margin = found(line("2026-03-01", GOODS, business=True, dispatched=True, special=MARGIN))
		self.assertFalse(margin.intra_community)
		new_means = found(line("2026-03-01", GOODS, dispatched=True, special=NEW_MEANS))
		self.assertIn("item 3(2)", new_means.exemption_source)
		by_customer = found(line("2026-03-01", GOODS, transport_end="DE"))
		self.assertEqual((by_customer.where, by_customer.intra_community), (MALTA, False))

	def test_goods_collected_by_a_consumer_take_place_in_malta(self):
		# Item 1(b): goods transported by the customer take place where the transport begins; the threshold and the
		# option of item 4 cover goods dispatched by or for the seller only.
		big = line("2026-02-01", GOODS, dispatched=True, net=1100000)
		collected = line("2026-03-01", GOODS, transport_end="DE")
		dispatched = line("2026-03-01", GOODS, dispatched=True)
		seller = Seller([big, collected, dispatched])
		self.assertEqual(seller.place(dispatched).where, "DE")
		by_customer = seller.place(collected)
		self.assertEqual((by_customer.where, by_customer.consumer_abroad), (MALTA, False))
		self.assertEqual(by_customer.source, f"{_P1}, item 1(b)")
		option = [(date(2026, 1, 1), None)]
		opted = found(line("2026-03-01", GOODS, transport_end="DE"), options=[], goods_options=option)
		self.assertEqual((opted.where, opted.source), (MALTA, f"{_P1}, item 1(b)"))
		self.assertEqual(found(line("2026-03-01", GOODS, dispatched=True), goods_options=option).where, "DE")

	def test_installed_goods_leave_the_distance_sales(self):
		installed = line("2026-03-01", GOODS, dispatched=True, installed=True, net=2000000)
		later = line("2026-04-01", GOODS, dispatched=True, country="FR")
		seller = Seller([installed, later])
		self.assertEqual(seller.place(installed).where, "DE")
		self.assertIn("Part One, item 2", seller.place(installed).source)
		self.assertFalse(seller.place(installed).consumer_abroad)
		self.assertEqual(seller.place(later).where, MALTA)

	def test_distance_sale_ends_where_the_transport_ends(self):
		big = line("2026-02-01", GOODS, dispatched=True, net=1100000)
		elsewhere = line("2026-03-01", GOODS, country="FR", dispatched=True, transport_end="DE")
		self.assertEqual(Seller([big, elsewhere]).place(elsewhere).where, "DE")

	def test_margin_and_excise_goods(self):
		margin = found(
			line("2026-03-01", GOODS, dispatched=True, special=MARGIN), options=[(date(2026, 1, 1), None)]
		)
		self.assertEqual(margin.where, MALTA)
		self.assertIn("4(4)", margin.source)
		self.assertIn(
			"4(1)(a)(iii)", found(line("2020-03-01", GOODS, dispatched=True, special=MARGIN)).source
		)
		excise = found(line("2020-03-01", GOODS, dispatched=True, special=EXCISE))
		self.assertEqual((excise.where, excise.consumer_abroad), ("DE", True))
		with self.assertRaises(NotCovered):
			found(line("2020-03-01", GOODS, dispatched=True))

	def test_goods_from_abroad(self):
		# The threshold of Part One, item 4(5) counts goods dispatched to any other Member State; the app counts those
		# dispatched from Malta only.
		with self.assertRaises(NotCovered):
			found(line("2026-03-01", GOODS, country="FR", dispatched=True, place_country="DE"))
		business = found(
			line("2026-03-01", GOODS, country="FR", business=True, dispatched=True, place_country="DE")
		)
		self.assertEqual((business.where, business.reverse_charge), ("DE", False))
		local = found(line("2026-03-01", GOODS, dispatched=True, place_country="DE"))
		self.assertEqual((local.where, local.consumer_abroad), ("DE", False))
		with self.assertRaises(NotCovered):
			found(line("2020-03-01", GOODS, country="FR", dispatched=True, place_country="DE"))
		with self.assertRaises(NotCovered):
			found(line("2026-03-01", GOODS, dispatched=True, place_country="CN"))
		self.assertEqual(
			found(line("2026-03-01", GOODS, country="US", dispatched=True, place_country="CN")).where,
			OUTSIDE_EU,
		)

	def test_other_rules_of_part_one(self):
		on_board = found(line("2026-03-01", GOODS, special=ON_BOARD_GOODS, place_country="IT"))
		self.assertEqual(on_board.where, "IT")
		self.assertIn("item 3", on_board.source)
		for special in (NETWORK,):
			with self.assertRaises(NotCovered):
				found(line("2026-03-01", GOODS, special=special))
		for on, provision in (("2026-03-01", "1(b), provisos"), ("2020-03-01", "1(d) (L.N. 250 of 2019)")):
			with self.assertRaises(NotCovered) as raised:
				found(line(on, GOODS, business=True, dispatched=True, triangular=True))
			self.assertIn(provision, str(raised.exception))
		with self.assertRaises(NotCovered):
			found(line("2009-12-31", GOODS))
		with self.assertRaises(MissingFact) as raised:
			found(line("2026-03-01", GOODS, country="", dispatched=True))
		self.assertEqual(raised.exception.field, place.TRANSPORT_END)


class TestServices(unittest.TestCase):
	def test_general_rule(self):
		business = found(line("2026-03-01", business=True))
		self.assertTrue(business.reverse_charge)
		self.assertIn("2(a) (L.N. 220 of 2020)", business.source)
		self.assertIn("2(1) (L.N. 133 of 2009)", found(line("2015-03-01", business=True)).source)
		self.assertEqual(found(line("2026-03-01")).where, MALTA)
		self.assertEqual(found(line("2026-03-01", country="US")).where, MALTA)
		self.assertEqual(found(line("2026-03-01", country="US", proof=True)).where, OUTSIDE_EU)
		self.assertEqual(found(line("2026-03-01", country="DE", proof=True)).where, MALTA)
		with self.assertRaises(UnknownCountry):
			found(line("2026-03-01", country="", business=True))

	def test_item_11(self):
		outside = found(line("2026-03-01", country="US", rule=CONSULTANCY))
		self.assertEqual(outside.where, OUTSIDE_EU)
		self.assertIn("item 11(c)", outside.source)
		self.assertEqual(found(line("2026-03-01", rule=CONSULTANCY)).where, MALTA)
		self.assertTrue(found(line("2026-03-01", business=True, rule=CONSULTANCY)).reverse_charge)
		self.assertIn("L.N. 133 of 2009", found(line("2010-06-01", country="US", rule=NETWORK_ACCESS)).source)
		with self.assertRaises(UnknownCountry):
			found(line("2026-03-01", country="", rule=CONSULTANCY))

	def test_services_at_a_place(self):
		for rule in (IMMOVABLE, PASSENGERS, RESTAURANT, ON_BOARD, SHORT_HIRE):
			consumer = found(line("2026-03-01", rule=rule, place_country="FR"))
			self.assertEqual((consumer.where, consumer.consumer_abroad), ("FR", True), rule)
			business = found(line("2026-03-01", rule=rule, business=True, place_country="FR"))
			self.assertEqual((business.where, business.business_abroad), ("FR", True), rule)
			self.assertEqual(found(line("2026-03-01", rule=rule, business=True)).where, MALTA, rule)
			self.assertEqual(found(line("2026-03-01", rule=rule, place_country="US")).where, OUTSIDE_EU, rule)

	def test_transport_and_intermediaries(self):
		with self.assertRaises(NotCovered):
			found(line("2026-03-01", rule=PASSENGERS_ACROSS))
		with self.assertRaises(NotCovered):
			found(line("2026-03-01", rule=GOODS_TRANSPORT_ACROSS))
		self.assertTrue(found(line("2026-03-01", rule=GOODS_TRANSPORT_ACROSS, business=True)).reverse_charge)
		for rule in (INTERMEDIARY, GOODS_TRANSPORT, INTRA_TRANSPORT):
			self.assertEqual(found(line("2026-03-01", rule=rule, place_country="IT")).where, "IT", rule)
			self.assertTrue(
				found(line("2026-03-01", rule=rule, business=True, place_country="IT")).reverse_charge
			)

	def test_events_and_activities_by_period(self):
		early = found(line("2010-06-01", rule=ACTIVITY, business=True, place_country="IT"))
		self.assertEqual((early.where, early.business_abroad), ("IT", True))
		self.assertTrue(
			found(line("2015-06-01", rule=ACTIVITY, business=True, place_country="IT")).reverse_charge
		)
		admission = found(line("2015-06-01", rule=ADMISSION, business=True, place_country="IT"))
		self.assertIn("6(1) (L.N. 133 of 2009 reg. 3)", admission.source)
		consumer = found(line("2015-06-01", rule=ADMISSION, place_country="IT"))
		self.assertIn("6(2)(a)", consumer.source)
		virtual_business = found(
			line("2026-06-01", rule=ADMISSION, business=True, virtual=True, place_country="IT")
		)
		self.assertTrue(virtual_business.reverse_charge)
		self.assertEqual(virtual_business.where, "DE")
		streamed = found(line("2026-06-01", rule=ACTIVITY, virtual=True))
		self.assertEqual((streamed.where, streamed.consumer_abroad), ("DE", True))
		self.assertIn("proviso", streamed.source)
		before = found(line("2024-06-01", rule=ACTIVITY, virtual=True))
		self.assertEqual(before.where, MALTA)

	def test_work_and_hire(self):
		for rule in (ANCILLARY_TRANSPORT, MOVABLE_WORK):
			self.assertEqual(found(line("2026-03-01", rule=rule, place_country="IT")).where, "IT", rule)
			self.assertTrue(
				found(line("2026-03-01", rule=rule, business=True, place_country="IT")).reverse_charge
			)
		self.assertEqual(found(line("2012-06-01", rule=LONG_HIRE)).where, MALTA)
		hire = found(line("2013-06-01", rule=LONG_HIRE))
		self.assertEqual((hire.where, hire.consumer_abroad), ("DE", True))
		self.assertIn("8(2), second paragraph", found(line("2014-06-01", rule=BOAT_HIRE)).source)
		self.assertEqual(found(line("2014-06-01", rule=BOAT_HIRE, place_country="IT")).where, "DE")

	def test_exemptions(self):
		exempt = found(line("2026-03-01", exemption=WITHOUT_CREDIT, exemption_item="item 12"))
		self.assertEqual(exempt.exemption, WITHOUT_CREDIT)
		self.assertEqual(exempt.exemption_source, "VAT Act, Fifth Schedule, Part Two, item 12")
		abroad = found(line("2026-03-01", rule=IMMOVABLE, place_country="IT", exemption=WITHOUT_CREDIT))
		self.assertEqual(abroad.exemption, "")


class TestOptions(unittest.TestCase):
	# docs/place-of-supply.md, "Readings", I.2: an option notified before 2025-04-17 covers both kinds for its whole
	# period; an option notified from that day covers its own kind.
	def test_option_notified_before_april_2025_covers_both_kinds(self):
		services_only = [(day("2024-01-01"), None)]
		for on in ("2025-03-01", "2025-05-01", "2027-06-01"):
			goods = line(on, GOODS, dispatched=True)
			self.assertEqual(found(goods, options=services_only, goods_options=[]).where, "DE", on)
		service = line("2025-05-01", TBE)
		self.assertEqual(found(service, options=[], goods_options=services_only).where, "DE")
		self.assertEqual(found(line("2025-05-01", GOODS, dispatched=True), options=services_only).where, "DE")

	def test_notice_date_decides(self):
		goods = line("2025-07-01", GOODS, dispatched=True)
		for notified, where in (("2025-04-16", "DE"), ("2025-04-17", MALTA)):
			option = [(day("2025-06-01"), None, day(notified))]
			self.assertEqual(found(goods, options=option, goods_options=[]).where, where, notified)
		# Without a notice date an option counts as notified 30 days before its first day (item 10(4); Part One,
		# item 4(5)(c)).
		for first, where in (("2025-04-17", "DE"), ("2025-05-16", "DE"), ("2025-05-17", MALTA)):
			option = [(day(first), None)]
			self.assertEqual(found(goods, options=option, goods_options=[]).where, where, first)
		self.assertTrue(oss_rules.joint_option(day("2025-06-01"), day("2025-04-16")))
		self.assertFalse(oss_rules.joint_option(day("2025-06-01"), day("2025-04-17")))
		self.assertTrue(oss_rules.joint_option(day("2025-05-16")))
		self.assertFalse(oss_rules.joint_option(day("2025-05-17")))

	def test_options_notified_from_april_2025_cover_their_kind(self):
		option = [(day("2025-06-01"), None, day("2025-04-20"))]
		service = line("2025-07-01", TBE)
		self.assertEqual(found(service, options=[], goods_options=option).where, MALTA)
		self.assertEqual(found(service, options=option, goods_options=[]).where, "DE")
		goods = line("2025-07-01", GOODS, dispatched=True)
		self.assertEqual(found(goods, options=option, goods_options=[]).where, MALTA)


class TestCustomers(unittest.TestCase):
	def test_business_customer_at_a_named_place(self):
		"""A hotel service in Italy: the VAT of a consumer is declared in the Union scheme, that of a business customer
		is not."""
		for business, abroad in ((True, False), (False, True)):
			sale = line("2026-03-01", business=business, rule=IMMOVABLE, place_country="IT")
			decided = found(sale)
			self.assertEqual(
				(decided.where, decided.consumer_abroad, decided.business_abroad), ("IT", abroad, business)
			)
			for article, categories in (
				(10, (place.UNION_10[SERVICES],) if abroad else place.OUTSIDE_10 + place.REVERSE_10),
				(11, (place.UNION_11[SERVICES],) if abroad else place.OUTSIDE_11 + place.REVERSE_11),
			):
				self.assertEqual(
					place.categories_for(decided, SERVICES, article, True, sale.posting_date), categories
				)

	def test_business_customer_with_a_maltese_vat_number(self):
		"""Goods dispatched to Germany for a customer with a VAT number of Malta: taxed in Malta, also after the
		threshold is exceeded and with the option for goods."""
		sale = line("2026-03-01", GOODS, business=True, dispatched=True, vat_country=MALTA)
		over = line("2026-02-01", GOODS, net=1_100_000, dispatched=True)
		for seller in (
			Seller([sale]),
			Seller([over, sale]),
			Seller([sale], goods_options=[(day("2025-01-01"), None)]),
		):
			decided = seller.place(sale)
			self.assertEqual((decided.where, decided.exemption, decided.consumer_abroad), (MALTA, "", False))
		self.assertEqual(Seller([over, sale]).place(over).where, "DE")

	def test_proof_of_the_business_status(self):
		for country, taxable in (("US", True), (MALTA, False), ("DE", False), ("", False)):
			sale = line("2026-03-01", country=country, proof=True, rule=IMMOVABLE, place_country="IT")
			self.assertEqual(sale.taxable_customer, taxable, country)
			self.assertEqual(found(sale).consumer_abroad, not taxable, country)
			self.assertFalse(replace(sale, proof=False).taxable_customer)

	def test_goods_counted_by_the_threshold(self):
		counted = line("2026-03-01", GOODS, dispatched=True)
		self.assertEqual(Seller([counted]).year(2026).total, 10000)
		for facts in (
			{"dispatched": False},
			{"business": True},
			{"installed": True},
			{"triangular": True},
			{"place_country": "IT"},
			{"country": MALTA},
			{"country": "US"},
			*({"special": special} for special in (NEW_MEANS, MARGIN, ON_BOARD_GOODS, NETWORK)),
		):
			self.assertEqual(Seller([replace(counted, **facts)]).year(2026).total, 0, facts)


class TestCorrections(unittest.TestCase):
	def test_credit_note_and_debit_note_take_the_place_of_their_original(self):
		original = line("2026-02-01", rule=IMMOVABLE, place_country="IT")
		for net, country in ((-10000, "FR"), (5000, "DE")):
			note = line("2026-03-01", net=net, country=country, against=original.invoice)
			seller = Seller([original, note])
			self.assertIs(seller.original(note), original)
			self.assertEqual(seller.place(note), seller.place(original))
			self.assertEqual(seller.place(note).where, "IT")
			self.assertEqual(found(note).where, MALTA)

	def test_original_below_the_threshold(self):
		original = line("2026-02-01", TBE, net=600_000)
		crossing = line("2026-05-01", TBE, net=900_000)
		credit = line("2026-06-01", TBE, net=-100_000, against=original.invoice)
		seller = Seller([original, crossing, credit])
		self.assertEqual([seller.place(sale).where for sale in seller.lines], [MALTA, "DE", MALTA])
		self.assertEqual(seller.place(replace(credit, against=None)).where, "DE")
		later = replace(credit, invoice="SINV-LATER", posting_date=day("2027-02-01"))
		self.assertEqual(seller.place(later).where, MALTA)
		self.assertEqual(seller.place(replace(later, against=None)).where, "DE")

	def test_original_of_an_earlier_year(self):
		"""An original outside the sales of the seller decides by the rules of its date and counts towards no total."""
		for on, net, country, where in (
			("2016-06-01", 5000, "DE", "DE"),
			("2024-06-01", 900_000, "DE", MALTA),
		):
			original = line(on, TBE, net=net, country=country)
			credit = line("2026-03-01", TBE, net=-net, country=country, against=original.invoice)
			seller = Seller([credit], originals=[original])
			self.assertEqual(seller.place(credit).where, where, on)
			self.assertEqual(seller.year(original.posting_date.year).total, 0)
			sold = line("2026-03-02", TBE, net=300_000)
			self.assertEqual(seller.place(sold).where, MALTA)
		streamed = line("2024-06-01", rule=ACTIVITY, virtual=True)
		credit = replace(
			streamed, invoice="SINV-CREDIT", posting_date=day("2026-03-01"), against=streamed.invoice
		)
		self.assertEqual(Seller([credit], originals=[streamed]).place(credit).where, MALTA)
		self.assertEqual(found(credit).where, "DE")

	def test_line_of_the_original(self):
		"""The line of the same kind and facts, else of the same kind and rule, else of the same kind, else the first."""
		general = line("2026-02-01")
		hotel = replace(general, rule=IMMOVABLE, place_country="IT")
		exempt = replace(general, exemption=WITHOUT_CREDIT, exemption_item="item 9")
		goods = replace(general, kind=GOODS)
		seller = Seller([goods, general, hotel, exempt])

		def corrected(**facts) -> Line:
			return seller.original(line("2026-03-01", net=-100, against=general.invoice, **facts))

		self.assertIs(corrected(), general)
		self.assertIs(corrected(rule=IMMOVABLE), hotel)
		self.assertIs(corrected(exemption=WITHOUT_CREDIT, exemption_item="item 9"), exempt)
		self.assertIs(corrected(exemption=WITHOUT_CREDIT, exemption_item="item 1"), general)
		self.assertIs(corrected(rule=IMMOVABLE, exemption=WITHOUT_CREDIT), hotel)
		self.assertIs(corrected(rule=RESTAURANT), general)
		self.assertIs(corrected(kind=GOODS, special=EXCISE), goods)
		self.assertIs(corrected(kind=TBE), goods)
		self.assertIsNone(seller.original(general))
		self.assertIsNone(seller.original(replace(general, against=general.invoice)))
		self.assertIsNone(seller.original(replace(general, against="SINV-UNKNOWN")))

	def test_lines_a_correction_may_belong_to(self):
		"""The lines named in corrects, the most similar first; without names the lines of the first similarity with one.
		A line correcting a correction belongs to the supplies of that one."""
		general = line("2026-02-01")
		hotel = replace(general, rule=IMMOVABLE, place_country="IT")
		exempt = replace(general, exemption=WITHOUT_CREDIT, exemption_item="item 9")
		goods = replace(general, kind=GOODS)
		credit = line("2026-03-01", net=-100, against=general.invoice, rule=IMMOVABLE)
		named = replace(credit, corrects=(goods.facts, hotel.facts))
		again = line("2026-03-02", against=credit.invoice, corrects=(named.facts,))
		seller = Seller([goods, general, hotel, exempt, named, again])
		self.assertEqual(seller.of_invoice(general.invoice), [goods, general, hotel, exempt])
		self.assertEqual(seller.of_invoice("SINV-UNKNOWN"), [])
		for each, expected in (
			(named, [hotel, goods]),
			(replace(named, rule="", corrects=(goods.facts, exempt.facts)), [exempt, goods]),
			(replace(named, rule="", kind=TBE), [goods, hotel]),
			(credit, [hotel]),
			(replace(credit, rule="", kind=TBE), [goods, general, hotel, exempt]),
			(replace(credit, rule=RESTAURANT), [general, hotel, exempt]),
			(replace(credit, corrects=(replace(goods, special=EXCISE).facts,)), [hotel]),
			(general, []),
		):
			self.assertEqual(seller.candidates(each), expected)
			self.assertEqual(seller.supplies(each), expected or [each])
			self.assertIs(seller.original(each), expected[0] if expected else None)
		self.assertEqual(seller.candidates(again), [named])
		self.assertEqual(seller.supplies(again), [hotel, goods])
		self.assertNotEqual(named.key, credit.key)

	def test_correction_of_a_correction(self):
		original = line("2026-02-01", rule=IMMOVABLE, place_country="IT")
		raised = line("2026-03-01", against=original.invoice)
		credit = line("2026-04-01", net=-100, against=raised.invoice)
		seller = Seller([original, raised, credit])
		self.assertIs(seller.corrected(credit), original)
		self.assertIs(seller.corrected(original), original)
		self.assertEqual(seller.place(credit).where, "IT")

	def test_totals_by_the_facts_of_the_original(self):
		"""A correction counts with its own amount and date when its original counts, whatever its own facts are."""
		consumer = line("2025-02-01", TBE, net=1_050_000)
		credit = line("2025-03-01", TBE, net=-100_000, business=True, against=consumer.invoice)
		business = line("2025-02-01", TBE, net=500_000, business=True)
		other = line("2025-03-01", TBE, net=-50_000, against=business.invoice)
		later = line("2026-02-01", TBE)
		seller = Seller([consumer, credit, business, other, later])
		self.assertEqual(seller.year(2025).total, 950_000)
		self.assertEqual(seller.year(2026).preceding, 950_000)
		self.assertEqual(seller.tbe_consumer_total(2025), 950_000)
		self.assertEqual(seller.place(later).where, MALTA)
		self.assertEqual(Seller([consumer, later]).place(later).where, "DE")
		old = line("2024-02-01", TBE, net=500_000)
		reduced = line("2026-01-10", TBE, net=-100_000, business=True, against=old.invoice)
		new = line("2026-02-01", TBE, net=1_050_000)
		self.assertEqual(Seller([reduced], originals=[old]).place(new).where, MALTA)
		self.assertEqual(Seller([reduced]).place(new).where, "DE")

	def test_debit_note_by_which_the_threshold_is_exceeded(self):
		original = line("2026-02-01", TBE, net=900_000)
		raised = line("2026-03-01", TBE, net=200_000, against=original.invoice)
		later = line("2026-04-01", TBE)
		seller = Seller([original, raised, later])
		self.assertIs(seller.year(2026).crossing, raised)
		self.assertEqual([seller.place(sale).where for sale in seller.lines], [MALTA, MALTA, "DE"])

	def test_evidence_limit_by_the_facts_of_the_original(self):
		consumer = line("2026-02-01", TBE, net=9_950_000)
		credit = line("2026-03-01", TBE, net=-100_000, business=True, against=consumer.invoice)
		sale = line("2026-04-01", TBE, net=100_000)
		self.assertTrue(Seller([consumer, credit, sale]).single_item_allowed(sale))
		self.assertFalse(Seller([consumer, sale]).single_item_allowed(sale))


class TestDateBoundaries(unittest.TestCase):
	"""Each date of a rule of place.py, on the day before and on the day itself."""

	def test_rules_from_2010(self):
		with self.assertRaises(NotCovered):
			found(line("2009-12-31"))
		self.assertEqual(found(line("2010-01-01")).where, MALTA)

	def test_events_from_2011(self):
		before = found(line("2010-12-31", rule=ACTIVITY, business=True, place_country="IT"))
		self.assertEqual((before.where, before.business_abroad), ("IT", True))
		self.assertEqual(before.source, f"{_P2}, item 6(1) (L.N. 133 of 2009)")
		after = found(line("2011-01-01", rule=ACTIVITY, business=True, place_country="IT"))
		self.assertEqual((after.where, after.reverse_charge), ("DE", True))

	def test_long_hire_from_2013(self):
		self.assertEqual(found(line("2012-12-31", rule=LONG_HIRE)).where, MALTA)
		hire = found(line("2013-01-01", rule=LONG_HIRE))
		self.assertEqual((hire.where, hire.consumer_abroad), ("DE", True))

	def test_virtual_activities_from_2025(self):
		self.assertEqual(found(line("2024-12-31", rule=ADMISSION, virtual=True)).where, MALTA)
		streamed = found(line("2025-01-01", rule=ADMISSION, virtual=True))
		self.assertEqual((streamed.where, streamed.consumer_abroad), ("DE", True))
		business = line("2024-12-31", rule=ADMISSION, business=True, virtual=True, place_country="IT")
		self.assertEqual(found(business).where, "IT")
		business = line("2025-01-01", rule=ADMISSION, business=True, virtual=True, place_country="IT")
		self.assertEqual(found(business).where, "DE")

	def test_distance_sales_from_july_2021(self):
		with self.assertRaises(NotCovered):
			found(line("2021-06-30", GOODS, dispatched=True))
		self.assertEqual(found(line("2021-07-01", GOODS, dispatched=True)).where, MALTA)
		excise = found(line("2021-06-30", GOODS, dispatched=True, special=EXCISE))
		self.assertEqual((excise.where, excise.source), ("DE", f"{_P1}, item 4(2) (L.N. 133 of 2009)"))
		self.assertEqual(found(line("2021-07-01", GOODS, dispatched=True, special=EXCISE)).where, MALTA)


class TestCategories(unittest.TestCase):
	def categories(self, sale: Line, article: int = 10, registered: bool = False, **seller):
		return place.categories_for(found(sale, **seller), sale.kind, article, registered, sale.posting_date)

	def test_article_10(self):
		self.assertEqual(
			self.categories(line("2026-03-01", GOODS, business=True, dispatched=True)), place.REVERSE_10
		)
		self.assertEqual(
			self.categories(line("2026-03-01", GOODS, country="US", dispatched=True)), place.WITH_CREDIT_10
		)
		self.assertEqual(
			self.categories(line("2026-03-01", exemption=WITHOUT_CREDIT)), place.WITHOUT_CREDIT_10
		)
		self.assertEqual(self.categories(line("2026-03-01")), place.MALTA_10 + place.DANGER_10)
		at_place = line("2026-03-01", rule=IMMOVABLE, business=True, place_country="FR")
		self.assertEqual(self.categories(at_place), place.OUTSIDE_10 + place.REVERSE_10)
		consumer = line("2026-03-01", rule=IMMOVABLE, place_country="FR")
		self.assertEqual(self.categories(consumer, registered=True), ("VAT Box 2 Services Union scheme",))
		self.assertEqual(self.categories(consumer), place.OUTSIDE_10)
		early = line("2020-03-01", rule=IMMOVABLE, place_country="FR")
		self.assertEqual(self.categories(early, registered=True), place.OUTSIDE_10)
		self.assertEqual(
			self.categories(line("2020-03-01", TBE, net=10), registered=True),
			place.MALTA_10 + place.DANGER_10,
		)

	def test_article_11(self):
		self.assertEqual(self.categories(line("2026-03-01", GOODS), 11), place.GOODS_MALTA_11)
		self.assertEqual(self.categories(line("2026-03-01"), 11), place.SERVICES_MALTA_11)
		intra = line("2026-03-01", GOODS, business=True, dispatched=True)
		self.assertEqual(self.categories(intra, 11), place.GOODS_MALTA_11)
		installed = line("2026-03-01", GOODS, place_country="IT", installed=True)
		self.assertEqual(self.categories(installed, 11), ("VAT Art 11 Box 1 Goods outside Malta",))
		at_place = line("2026-03-01", rule=RESTAURANT, business=True, place_country="FR")
		self.assertEqual(self.categories(at_place, 11), place.OUTSIDE_11 + place.REVERSE_11)
		self.assertEqual(self.categories(line("2026-03-01", business=True), 11), place.REVERSE_11)

	def test_expected_category_by_rate(self):
		sale = line("2026-03-01")
		self.assertEqual(
			place.expected_category(found(sale), SERVICES, 10, False, sale.posting_date, 5),
			"VAT Box 19/24 Malta 5%",
		)
		self.assertEqual(place.expected_category(found(sale), SERVICES, 10, False), "VAT Box 18/23 Malta 18%")
		self.assertEqual(
			place.expected_category(found(sale), SERVICES, 11, False), "VAT Art 11 Box 2 Services in Malta"
		)

	def test_expected_category_of_each_rate(self):
		sale = line("2026-03-01")
		self.assertEqual(
			{
				rate: place.expected_category(found(sale), SERVICES, 10, False, sale.posting_date, rate)
				for rate in (18, 12, 7, 5, 0)
			},
			{
				18: "VAT Box 18/23 Malta 18%",
				12: "VAT Box 18b/23b Malta 12%",
				7: "VAT Box 18a/23a Malta 7%",
				5: "VAT Box 19/24 Malta 5%",
				0: "VAT Box 18/23 Malta 18%",
			},
		)
		self.assertEqual(sorted(place.MALTA_BY_RATE), [5, 7, 12, 18])

	def test_expected_category_of_a_capital_asset(self):
		def expected(sale: Line, article: int, capital_asset: bool) -> str | None:
			return place.expected_category(
				found(sale), sale.kind, article, False, sale.posting_date, capital_asset=capital_asset
			)

		in_malta = line("2026-03-01", GOODS)
		intra = line("2026-03-01", GOODS, business=True, dispatched=True)
		for sale in (in_malta, intra):
			self.assertEqual(expected(sale, 11, True), "VAT Art 11 Box 1 Sale of capital asset")
			self.assertEqual(expected(sale, 11, False), "VAT Art 11 Box 1 Sale of goods")
		self.assertEqual(expected(in_malta, 10, True), "VAT Box 18/23 Malta 18%")
		self.assertFalse(in_malta.capital_asset)
		self.assertEqual(
			place.expected_category(found(in_malta), GOODS, 11, False, in_malta.posting_date),
			"VAT Art 11 Box 1 Sale of goods",
		)
		installed = line("2026-03-01", GOODS, place_country="IT", installed=True)
		self.assertEqual(expected(installed, 11, True), "VAT Art 11 Box 1 Goods outside Malta")

	def test_capital_asset_outside_malta_under_article_11(self):
		# A fixed-asset line outside Malta carries the category of its place; declaration.turnover_amount leaves it
		# out of the turnover (Sixth Schedule, definition 3(2)).
		def expected(sale: Line, capital_asset: bool, registered: bool, **seller) -> str | None:
			return place.expected_category(
				found(sale, **seller),
				sale.kind,
				11,
				registered,
				sale.posting_date,
				capital_asset=capital_asset,
			)

		option = [(date(2023, 1, 1), None)]
		for year in (2024, 2025):
			on = f"{year}-03-01"
			cases = {
				"VAT Art 11 Box 1 Goods outside Malta": (line(on, GOODS, place_country="IT"), False, {}),
				"VAT Art 11 Box 2 Services outside Malta": (line(on, country="US", business=True), False, {}),
				"VAT Art 11 Box 2 Services EU business customer liable": (line(on, business=True), False, {}),
				"VAT Art 11 Box 2 Services Union scheme": (
					line(on, rule=IMMOVABLE, place_country="FR"),
					True,
					{"registrations": [(date(2023, 1, 1), None)]},
				),
				"VAT Art 11 Box 1 Goods distance sales Union scheme": (
					line(on, GOODS, dispatched=True),
					True,
					{"options": [], "goods_options": option, "registrations": [(date(2023, 1, 1), None)]},
				),
			}
			for category, (sale, registered, seller) in cases.items():
				with self.subTest(year=year, category=category):
					self.assertNotEqual(found(sale, **seller).where, MALTA)
					self.assertEqual(expected(sale, True, registered, **seller), category)
					self.assertEqual(expected(sale, False, registered, **seller), category)

	def test_expected_category_of_an_intangible_capital_asset(self):
		def expected(sale: Line, capital_asset: bool) -> str | None:
			return place.expected_category(
				found(sale), sale.kind, 11, False, sale.posting_date, capital_asset=capital_asset
			)

		self.assertEqual(
			place.SERVICES_MALTA_11,
			("VAT Art 11 Box 2 Services in Malta", "VAT Art 11 Box 2 Sale of capital asset"),
		)
		in_malta = line("2026-03-01")
		self.assertEqual(expected(in_malta, True), "VAT Art 11 Box 2 Sale of capital asset")
		self.assertEqual(expected(in_malta, False), "VAT Art 11 Box 2 Services in Malta")
		self.assertEqual(
			place.expected_category(found(in_malta), SERVICES, 11, False, in_malta.posting_date),
			"VAT Art 11 Box 2 Services in Malta",
		)
		self.assertEqual(
			expected(line("2026-03-01", TBE, net=10), True), "VAT Art 11 Box 2 Sale of capital asset"
		)
		self.assertEqual(expected(line("2026-03-01", business=True), True), place.REVERSE_11[0])
		self.assertEqual(
			place.expected_category(
				found(in_malta), SERVICES, 10, False, in_malta.posting_date, capital_asset=True
			),
			"VAT Box 18/23 Malta 18%",
		)


if __name__ == "__main__":
	unittest.main()
