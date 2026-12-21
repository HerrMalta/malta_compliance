"""Tests of the VAT return and of the settlement amounts (README, "VAT return"). All figures are invented. The
modules under test import no Frappe, so the tests also run without a site.

Run: bench --site <test site> run-tests --module malta_compliance.tests.test_vat_return
  or: python -m unittest malta_compliance.tests.test_vat_return
"""

import unittest
from dataclasses import replace
from datetime import date
from fractions import Fraction

from malta_compliance.vat import categories, return_form
from malta_compliance.vat.categories import (
	ARTICLE_11,
	ARTICLE_12,
	BASE,
	CATEGORIES,
	NO_RETURN_BOX,
	NOT_DEDUCTIBLE,
	RATE,
	TARGETS,
	TEMPLATE_ACCOUNTS,
	TEMPLATE_RATE,
)
from malta_compliance.vat.return_form import LINE, LINES, SUB, SUB_BY_RATE, Invoice, Part, compute

EU_SERVICES = "VAT Box 3/6 9a/13a EU services reverse charge"
EU_GOODS = "VAT Box 3/6 9/13 EU goods for resale reverse charge"
EU_CAPITAL = "VAT Box 3/6 10/14 EU capital goods reverse charge"
NON_EU = "VAT Box 4/7 11/15 Non-EU services reverse charge"
PRIVATE = "VAT Box 3/6 EU goods for private use not deductible"
OVERHEADS = "VAT Box 31/37 Malta services and overheads 18%"
CAPITAL = "VAT Box 30/36 Malta capital goods 18%"
EU_CUSTOMER = "VAT Box 1 EU business customer liable"
OUTSIDE_MALTA = "VAT Box 2 Supply outside Malta"
MALTA_18 = "VAT Box 18/23 Malta 18%"
EXEMPT = "VAT Box 20 Exempt with credit or export"
CAPITAL_5 = "VAT Box 30/36 Malta capital goods 5%"
EU_CAPITAL_5 = "VAT Box 3/6 10/14 EU capital goods reverse charge 5%"
EU_GOODS_5 = "VAT Box 3/6 9/13 EU goods for resale reverse charge 5%"
EU_GOODS_EXEMPT = "VAT Box 3/6 9/13 EU goods for resale exempt 0%"
EU_SERVICES_5 = "VAT Box 3/6 9a/13a EU services reverse charge 5%"
EU_SERVICES_12 = "VAT Box 3/6 9a/13a EU services reverse charge 12%"
NON_EU_5 = "VAT Box 4/7 11/15 Non-EU services reverse charge 5%"
NON_EU_12 = "VAT Box 4/7 11/15 Non-EU services reverse charge 12%"
EU_NOT_DEDUCTIBLE_18 = "VAT Box 3/6 EU purchases not deductible 18%"
EU_NOT_DEDUCTIBLE_5 = "VAT Box 3/6 EU purchases not deductible 5%"
PRIVATE_5 = "VAT Box 3/6 EU goods for private use not deductible 5%"
NON_EU_NOT_DEDUCTIBLE = "VAT Box 4/7 Non-EU services not deductible"
NON_EU_PRIVATE = "VAT Box 4/7 Non-EU services for private use not deductible"
TAX_IN_DANGER = "VAT Box 18 Malta tax in danger customer liable"
EU_NOT_DEDUCTIBLE_12 = "VAT Box 3/6 EU purchases not deductible 12%"
EU_NOT_DEDUCTIBLE_7 = "VAT Box 3/6 EU purchases not deductible 7%"
NON_EU_NOT_DEDUCTIBLE_REDUCED = tuple(f"VAT Box 4/7 Non-EU services not deductible {r}%" for r in (12, 7, 5))
NON_EU_PRIVATE_REDUCED = tuple(
	f"VAT Box 4/7 Non-EU services for private use not deductible {r}%" for r in (12, 7, 5)
)
EU_SERVICES_7 = "VAT Box 3/6 9a/13a EU services reverse charge 7%"
NON_EU_7 = "VAT Box 4/7 11/15 Non-EU services reverse charge 7%"
TAX_IN_DANGER_REDUCED = {
	"18a": "VAT Box 18a Malta tax in danger customer liable 7%",
	"18b": "VAT Box 18b Malta tax in danger customer liable 12%",
	"19": "VAT Box 19 Malta tax in danger customer liable 5%",
}
MALTA_5 = "VAT Box 19/24 Malta 5%"
RESALE = "VAT Box 27/34 Malta goods for resale 18%"

_numbers = iter(range(1, 1000))


def sale(category: str, base: int, vat: int = 0, rate: float = 0) -> Invoice:
	return Invoice(
		"Sales Invoice", f"SINV-{next(_numbers)}", "2030-02-01", "Customer", category, base, vat, 0, (rate,)
	)


def purchase(category: str, base: int, output: int = 0, input_vat: int = 0, rates=(18,)) -> Invoice:
	return Invoice(
		"Purchase Invoice",
		f"PINV-{next(_numbers)}",
		"2030-02-01",
		"Supplier",
		category,
		base,
		output,
		input_vat,
		rates,
	)


def reverse_charge(category: str, base: int, rate: int = 18) -> Invoice:
	vat = base * rate // 100
	return purchase(category, base, vat, vat, (rate, rate))


class TestLayout(unittest.TestCase):
	def test_keys_unique_and_parents_exist(self):
		keys = [line.key for line in LINES]
		self.assertEqual(len(keys), len(set(keys)))
		for line in LINES:
			if line.kind == SUB:
				self.assertIn(line.parent, LINE)
				self.assertEqual(LINE[line.parent].kind, return_form.BOX)

	def test_boxes_of_the_form(self):
		self.assertEqual(LINE["3"].box, "3/6")
		self.assertEqual(LINE["9a"].box, "9a/13a")
		self.assertEqual(LINE["19"].box, "19/24")
		self.assertEqual(LINE["17"].box, "17")
		self.assertEqual(LINE["26"].box, "26")
		self.assertEqual(LINE["42"].box, "42")
		self.assertEqual(LINE["1"].columns, return_form.BASE_ONLY)
		self.assertEqual(LINE["26"].columns, return_form.TAX_ONLY)

	def test_every_category_target_exists(self):
		for title, direction, targets, _rows in CATEGORIES:
			self.assertIn(direction, (categories.SALES, categories.PURCHASE))
			if title == NO_RETURN_BOX:
				self.assertEqual(targets, ())
				continue
			self.assertTrue(targets, title)
			for line_key, selector, part in targets:
				self.assertEqual(LINE[line_key].kind, return_form.BOX, title)
				if selector not in (None, RATE):
					self.assertEqual(LINE[selector].parent, line_key, title)
				if part == BASE:
					self.assertNotEqual(LINE[line_key].columns, return_form.TAX_ONLY, title)
				else:
					self.assertTrue(LINE[line_key].tax_box, title)

	def test_every_line_of_the_return_has_a_category(self):
		# A box or sub-line is reached directly, or through a RATE target at the rate of the category's template.
		reached = set()
		for title, _direction, targets, _rows in CATEGORIES:
			for line_key, selector, _part in targets:
				reached.add(line_key)
				if selector == RATE:
					reached.add(SUB_BY_RATE.get((line_key, TEMPLATE_RATE.get(title, 0))))
				elif selector:
					reached.add(selector)
		lines = {line.key for line in LINES if line.kind in (return_form.BOX, SUB)}
		self.assertEqual(lines - reached, set())

	def test_template_rows(self):
		for title, direction, _targets, rows in CATEGORIES:
			for key, rate, add_deduct in rows:
				self.assertIn(key, TEMPLATE_ACCOUNTS, title)
				self.assertIn(add_deduct, ("Add", "Deduct"), title)
				self.assertEqual(rate, rows[0][1], title)
			if direction == categories.SALES:
				self.assertTrue(all(add_deduct == "Add" for *_, add_deduct in rows), title)
		self.assertEqual(TEMPLATE_ACCOUNTS[categories.COST], "5960")
		self.assertEqual(
			NOT_DEDUCTIBLE,
			{
				EU_NOT_DEDUCTIBLE_18,
				EU_NOT_DEDUCTIBLE_5,
				EU_NOT_DEDUCTIBLE_12,
				EU_NOT_DEDUCTIBLE_7,
				NON_EU_NOT_DEDUCTIBLE,
				*NON_EU_NOT_DEDUCTIBLE_REDUCED,
			},
		)
		rows_of = {title: rows for title, _direction, _targets, rows in CATEGORIES}
		for title in (PRIVATE, PRIVATE_5, NON_EU_PRIVATE, *NON_EU_PRIVATE_REDUCED):
			self.assertEqual(
				[(k, a) for k, _r, a in rows_of[title]], [("private_vat", "Add"), ("output_reverse", "Deduct")]
			)
		for title in NOT_DEDUCTIBLE:
			self.assertEqual(
				[(k, a) for k, _r, a in rows_of[title]], [(categories.COST, "Add"), ("output_reverse", "Deduct")]
			)

	def test_renamed_category(self):
		self.assertIn("VAT Box 19/24 Malta 5%", TARGETS)
		self.assertNotIn("VAT Box 18/24 Malta 5%", TARGETS)
		self.assertEqual(categories.RENAMED["VAT Box 18/24 Malta 5%"][0], "VAT Box 19/24 Malta 5%")


class TestCompute(unittest.TestCase):
	def test_sales_outside_malta(self):
		r = compute([sale(EU_CUSTOMER, 1_000_000), sale(OUTSIDE_MALTA, 50_000), sale(EU_CUSTOMER, -20_000)])
		self.assertEqual(r.base("1"), 980_000)
		self.assertEqual(r.base("2"), 50_000)
		self.assertEqual(r.amounts["5"], [1_030_000, 0])
		self.assertEqual(r.tax("42"), 0)
		self.assertEqual(r.tax("payable"), 0)

	def test_reverse_charge_nets_to_zero(self):
		r = compute(
			[
				reverse_charge(EU_SERVICES, 40_000),
				reverse_charge(EU_CAPITAL, 100_000),
				reverse_charge(NON_EU, 10_000),
			]
		)
		self.assertEqual(r.amounts["3"], [140_000, 25_200])
		self.assertEqual(r.amounts["3_ic"], [140_000, 25_200])
		self.assertEqual(r.amounts["4"], [10_000, 1_800])
		self.assertEqual(r.amounts["4_malta"], [10_000, 1_800])
		self.assertEqual(r.amounts["5"], [150_000, 27_000])
		self.assertEqual(r.amounts["9a"], [40_000, 7_200])
		self.assertEqual(r.amounts["10"], [100_000, 18_000])
		self.assertEqual(r.amounts["10_rc18"], [100_000, 18_000])
		self.assertEqual(r.amounts["11"], [10_000, 1_800])
		self.assertEqual(r.amounts["12"], [150_000, 27_000])
		self.assertEqual(r.amounts["17"], [0, 0])
		self.assertEqual(r.tax("42"), 0)

	def test_private_goods_enter_box_17(self):
		r = compute([purchase(PRIVATE, 20_000, output=3_600, rates=(18, 18))])
		self.assertEqual(r.amounts["3"], [20_000, 3_600])
		self.assertEqual(r.amounts["3_nr18"], [20_000, 3_600])
		self.assertEqual(r.amounts["3_ic"], [0, 0])
		self.assertEqual(r.amounts["12"], [0, 0])
		self.assertEqual(r.amounts["17"], [20_000, 3_600])
		self.assertEqual(r.tax("26"), 3_600)
		self.assertEqual(r.tax("42"), 3_600)
		self.assertEqual(r.tax("payable"), 3_600)
		self.assertEqual(r.tax("excess"), 0)

	def test_domestic_purchases_give_an_excess_credit(self):
		r = compute([sale(MALTA_18, 30_000, 5_400, 18), purchase(OVERHEADS, 100_000, input_vat=18_000)])
		self.assertEqual(r.amounts["18"], [30_000, 5_400])
		self.assertEqual(r.amounts["18_taxable"], [30_000, 5_400])
		self.assertEqual(r.amounts["22"], [30_000, 5_400])
		self.assertEqual(r.tax("26"), 5_400)
		self.assertEqual(r.amounts["31"], [100_000, 18_000])
		self.assertEqual(r.amounts["33"], [100_000, 18_000])
		self.assertEqual(r.tax("42"), -12_600)
		self.assertEqual(r.tax("excess"), 12_600)
		self.assertEqual(r.tax("payable"), -12_600)

	def test_adjustments_and_credit_brought_forward(self):
		invoices = [sale(MALTA_18, 100_000, 18_000, 18), purchase(OVERHEADS, 50_000, input_vat=9_000)]
		r = compute(
			invoices, adjustment_vat_department=500, adjustment_registered_person=200, credit_bf=10_000
		)
		self.assertEqual(r.tax("40"), 500)
		self.assertEqual(r.tax("41"), 200)
		self.assertEqual(r.tax("42"), 18_000 + 500 - 9_000 - 200)
		self.assertEqual(r.tax("bf"), 10_000)
		self.assertEqual(r.tax("payable"), 9_300 - 10_000)
		self.assertEqual(r.tax("excess"), 700)

	def test_sub_line_by_rate(self):
		r = compute(
			[reverse_charge(EU_GOODS, 10_000, 5), purchase(CAPITAL, 20_000, input_vat=1_000, rates=(5,))]
		)
		self.assertEqual(r.amounts["9"], [10_000, 500])
		self.assertEqual(r.amounts["9_rc5"], [10_000, 500])
		self.assertEqual(r.amounts["30"], [20_000, 1_000])
		self.assertEqual(r.amounts["30_5"], [20_000, 1_000])
		self.assertEqual(r.amounts["30_18"], [0, 0])
		self.assertEqual(r.notes, [])

	def test_rate_without_sub_line_counts_in_the_box(self):
		r = compute([reverse_charge(EU_CAPITAL, 10_000, 7)])
		self.assertEqual(r.amounts["10"], [10_000, 700])
		self.assertEqual(r.amounts["10_rc18"], [0, 0])
		self.assertEqual(r.amounts["10_rc5"], [0, 0])
		self.assertEqual(len(r.notes), 1)
		self.assertIn("7%", r.notes[0])

	def test_categories_outside_the_return(self):
		outside = purchase(NO_RETURN_BOX, 5_000, rates=())
		unknown = purchase("", 7_000, rates=())
		other = purchase("Some other category", 9_000, rates=())
		r = compute([outside, unknown, other, sale(EXEMPT, 1_000)])
		self.assertEqual(r.outside, [outside])
		self.assertEqual(r.unknown, [unknown, other])
		self.assertEqual(len(r.counted), 1)
		self.assertEqual(r.base("20"), 1_000)
		self.assertEqual(r.base("33"), 0)

	def test_correction_of_an_invoice_of_another_registration(self):
		"""A credit note with the category of Article 11 or Article 12 of its original stands beside the return; one
		with another category than its original, or an invoice, is unknown."""
		for title in (ARTICLE_11[0].title, ARTICLE_12[0].title):
			credit = replace(sale(title, -5_000), corrected=title)
			other = replace(sale(title, -5_000), corrected=EXEMPT)
			invoice = sale(title, 5_000)
			unnamed = sale("", -5_000)
			r = compute([credit, other, invoice, unnamed])
			self.assertEqual(r.other_registration, [credit], title)
			self.assertEqual(r.unknown, [other, invoice, unnamed], title)
			self.assertEqual(r.counted, [])
		returned = replace(sale(EXEMPT, -1_000), corrected=EXEMPT)
		self.assertEqual(compute([returned]).counted, [returned])

	def test_vat_in_a_box_without_vat_is_noted(self):
		r = compute([sale(EU_CUSTOMER, 10_000, 1_800, 18)])
		self.assertEqual(r.amounts["1"], [10_000, 0])
		self.assertEqual(len(r.notes), 1)
		self.assertIn("output VAT 18.00", r.notes[0])

	def test_entries_listed_under_the_most_specific_line(self):
		services = reverse_charge(EU_SERVICES, 10_000)
		private = purchase(PRIVATE, 2_000, output=360, rates=(18, 18))
		r = compute([services, private])
		self.assertEqual([e[0] for e in r.entries["3_ic"]], [services])
		self.assertEqual([e[0] for e in r.entries["3_nr18"]], [private])
		self.assertEqual([e[0] for e in r.entries["9a"]], [services])
		self.assertNotIn("3", r.entries)


class TestCategoriesOfEveryLine(unittest.TestCase):
	"""The categories of the sub-lines at reduced rates, exempt acquisitions, VAT without deduction and supplies
	whose VAT the customer pays."""

	def test_capital_goods_at_5_percent(self):
		r = compute([purchase(CAPITAL_5, 20_000, input_vat=1_000, rates=(5,))])
		self.assertEqual(r.amounts["30_5"], [20_000, 1_000])
		self.assertEqual(r.amounts["30_18"], [0, 0])
		self.assertEqual(r.amounts["33"], [20_000, 1_000])
		self.assertEqual(r.tax("42"), -1_000)
		self.assertEqual(r.notes, [])

	def test_reverse_charge_at_5_percent(self):
		r = compute([reverse_charge(EU_CAPITAL_5, 10_000, 5), reverse_charge(EU_GOODS_5, 4_000, 5)])
		self.assertEqual(r.amounts["3_ic"], [14_000, 700])
		self.assertEqual(r.amounts["10_rc5"], [10_000, 500])
		self.assertEqual(r.amounts["10_rc18"], [0, 0])
		self.assertEqual(r.amounts["9_rc5"], [4_000, 200])
		self.assertEqual(r.amounts["12"], [14_000, 700])
		self.assertEqual(r.amounts["17"], [0, 0])
		self.assertEqual(r.notes, [])

	def test_exempt_acquisition_has_no_vat(self):
		r = compute([purchase(EU_GOODS_EXEMPT, 30_000, rates=())])
		self.assertEqual(r.amounts["3"], [30_000, 0])
		self.assertEqual(r.amounts["3_ic"], [30_000, 0])
		self.assertEqual(r.amounts["9"], [30_000, 0])
		self.assertEqual(r.amounts["9_rc0"], [30_000, 0])
		self.assertEqual(r.amounts["17"], [0, 0])
		self.assertEqual(r.tax("42"), 0)
		self.assertEqual([e[0].category for e in r.entries["9_rc0"]], [EU_GOODS_EXEMPT])
		self.assertEqual(r.notes, [])

	def test_services_at_reduced_rates(self):
		r = compute(
			[
				reverse_charge(EU_SERVICES_5, 10_000, 5),
				reverse_charge(EU_SERVICES_12, 10_000, 12),
				reverse_charge(NON_EU_5, 2_000, 5),
				reverse_charge(NON_EU_12, 2_000, 12),
			]
		)
		self.assertEqual(r.amounts["3_ic"], [20_000, 1_700])
		self.assertEqual(r.amounts["9a"], [20_000, 1_700])
		self.assertEqual(r.amounts["4_malta"], [4_000, 340])
		self.assertEqual(r.amounts["11"], [4_000, 340])
		self.assertEqual(r.amounts["17"], [0, 0])

	def test_vat_without_deduction_enters_box_17(self):
		r = compute(
			[
				purchase(EU_NOT_DEDUCTIBLE_18, 10_000, output=1_800, rates=(18,)),
				purchase(EU_NOT_DEDUCTIBLE_5, 4_000, output=200, rates=(5,)),
				purchase(PRIVATE_5, 2_000, output=100, rates=(5, 5)),
				purchase(NON_EU_NOT_DEDUCTIBLE, 5_000, output=900, rates=(18,)),
				purchase(NON_EU_PRIVATE, 1_000, output=180, rates=(18, 18)),
			]
		)
		self.assertEqual(r.amounts["3_nr18"], [10_000, 1_800])
		self.assertEqual(r.amounts["3_nr5"], [6_000, 300])
		self.assertEqual(r.amounts["3_ic"], [0, 0])
		self.assertEqual(r.amounts["4_nr"], [6_000, 1_080])
		self.assertEqual(r.amounts["4_malta"], [0, 0])
		self.assertEqual(r.amounts["12"], [0, 0])
		self.assertEqual(r.amounts["17"], [22_000, 3_180])
		self.assertEqual(r.tax("42"), 3_180)
		self.assertEqual(r.booked, 3_180)
		self.assertEqual(r.notes, [])

	def test_vat_without_deduction_with_amount_rows(self):
		# A VAT row holding the amount carries no rate; the template's rate gives the sub-line.
		r = compute([purchase(EU_NOT_DEDUCTIBLE_5, 4_000, output=200, rates=())])
		self.assertEqual(r.amounts["3_nr5"], [4_000, 200])

	def test_tax_in_danger_holds_the_value_only(self):
		r = compute([sale(TAX_IN_DANGER, 50_000), sale(MALTA_18, 10_000, 1_800, 18)])
		self.assertEqual(r.amounts["18"], [60_000, 1_800])
		self.assertEqual(r.amounts["18_danger"], [50_000, 0])
		self.assertEqual(r.amounts["18_taxable"], [10_000, 1_800])
		self.assertEqual(r.amounts["22"], [60_000, 1_800])
		self.assertEqual(r.tax("42"), 1_800)
		self.assertEqual(LINE["18_danger"].columns, return_form.BASE_ONLY)


class TestReducedRates(unittest.TestCase):
	"""The categories of the reduced rates for supplies whose VAT the customer pays, reverse charges at 7% and VAT
	without deduction at every rate."""

	def test_tax_in_danger_at_reduced_rates(self):
		r = compute([sale(title, 10_000) for title in TAX_IN_DANGER_REDUCED.values()])
		for box in TAX_IN_DANGER_REDUCED:
			self.assertEqual(r.amounts[box], [10_000, 0], box)
		self.assertEqual(r.amounts["22"], [30_000, 0])
		self.assertEqual(r.tax("42"), 0)
		self.assertEqual(r.notes, [])

	def test_reverse_charge_at_7_percent(self):
		r = compute([reverse_charge(EU_SERVICES_7, 10_000, 7), reverse_charge(NON_EU_7, 2_000, 7)])
		self.assertEqual(r.amounts["3_ic"], [10_000, 700])
		self.assertEqual(r.amounts["9a"], [10_000, 700])
		self.assertEqual(r.amounts["4_malta"], [2_000, 140])
		self.assertEqual(r.amounts["11"], [2_000, 140])
		self.assertEqual(r.amounts["17"], [0, 0])
		self.assertEqual(r.notes, [])

	def test_vat_without_deduction_at_reduced_rates(self):
		invoices = [
			purchase(EU_NOT_DEDUCTIBLE_12, 10_000, output=1_200, rates=(12,)),
			purchase(EU_NOT_DEDUCTIBLE_7, 10_000, output=700, rates=(7,)),
		]
		for rate, title in zip((12, 7, 5), NON_EU_NOT_DEDUCTIBLE_REDUCED, strict=True):
			invoices.append(purchase(title, 1_000, output=rate * 10, rates=(rate,)))
		for rate, title in zip((12, 7, 5), NON_EU_PRIVATE_REDUCED, strict=True):
			invoices.append(purchase(title, 1_000, output=rate * 10, rates=(rate, rate)))
		r = compute(invoices)
		self.assertEqual(r.amounts["3_nr12"], [10_000, 1_200])
		self.assertEqual(r.amounts["3_nr7"], [10_000, 700])
		self.assertEqual(r.amounts["4_nr"], [6_000, 480])
		self.assertEqual(r.amounts["12"], [0, 0])
		self.assertEqual(r.amounts["17"], [26_000, 2_380])
		self.assertEqual(r.booked, 2_380)
		self.assertEqual(r.notes, [])


def lines(category: str, *parts: Part, rows=(18,), doctype: str = "Purchase Invoice") -> Invoice:
	"""An invoice whose lines carry the rates of `parts`, with VAT rows at `rows`."""
	return Invoice(
		doctype,
		f"{'SINV' if doctype == 'Sales Invoice' else 'PINV'}-{next(_numbers)}",
		"2030-02-01",
		"Party",
		category,
		sum(p.base for p in parts),
		sum(p.output_vat for p in parts),
		sum(p.input_vat for p in parts),
		rows,
		parts,
	)


class TestLinesAtSeveralRates(unittest.TestCase):
	"""An invoice whose lines carry rates other than its category's enters each rate in the category of its kind at
	that rate (categories.RATE_KINDS, return_form.pieces)."""

	def test_every_kind_holds_one_direction_and_its_rates(self):
		for kind in categories.RATE_KINDS:
			titles = [title for title in kind.values() if title != NO_RETURN_BOX]
			self.assertEqual(len({categories.DIRECTION[title] for title in titles}), 1, titles)
			for rate, title in kind.items():
				if title == NO_RETURN_BOX:
					self.assertEqual(rate, 0)
					continue
				self.assertEqual(TEMPLATE_RATE.get(title, 0), rate, title)
				self.assertIs(categories.KIND_OF[title], kind)
				self.assertEqual(categories.at_rate(title, rate), title)
		self.assertIsNone(categories.at_rate(EU_CUSTOMER, 18))
		self.assertIsNone(categories.at_rate(OVERHEADS, None))
		self.assertEqual(categories.ITEM_TAX_RATES, (18, 12, 7, 5, 0))

	def test_purchase_with_lines_at_two_rates(self):
		invoice = lines(OVERHEADS, Part(18, 10_000, 0, 1_800), Part(7, 5_000, 0, 350))
		r = compute([invoice])
		self.assertEqual(r.amounts["31"], [10_000, 1_800])
		self.assertEqual(r.amounts["31a"], [5_000, 350])
		self.assertEqual(r.amounts["33"], [15_000, 2_150])
		self.assertEqual(r.tax("42"), -2_150)
		self.assertEqual(r.booked, -2_150)
		entry, base, booked = r.entries["31a"][0]
		self.assertEqual(
			(entry.name, entry.category, base, booked),
			(invoice.name, categories.at_rate(OVERHEADS, 7), 5_000, 350),
		)
		self.assertEqual(r.notes, [])

	def test_sale_with_lines_at_two_rates(self):
		r = compute([lines(MALTA_18, Part(18, 10_000, 1_800), Part(5, 2_000, 100), doctype="Sales Invoice")])
		self.assertEqual(r.amounts["18_taxable"], [10_000, 1_800])
		self.assertEqual(r.amounts["19"], [2_000, 100])
		self.assertEqual(r.tax("26"), 1_900)
		self.assertEqual(r.notes, [])

	def test_all_lines_at_another_rate_than_the_rows(self):
		r = compute([lines(OVERHEADS, Part(7, 5_000, 0, 350))])
		self.assertEqual(r.amounts["31"], [0, 0])
		self.assertEqual(r.amounts["31a"], [5_000, 350])

	def test_lines_at_the_rate_of_the_rows_stay_whole(self):
		invoice = lines(OVERHEADS, Part(18, 10_000, 0, 1_800))
		r = compute([invoice])
		self.assertEqual(r.entries["31"], [(invoice, 10_000, 1_800)])

	def test_reverse_charge_of_goods_at_two_rates(self):
		r = compute(
			[lines(EU_GOODS, Part(18, 10_000, 1_800, 1_800), Part(5, 4_000, 200, 200), rows=(18, 18))]
		)
		self.assertEqual(r.amounts["3_ic"], [14_000, 2_000])
		self.assertEqual(r.amounts["9_rc18"], [10_000, 1_800])
		self.assertEqual(r.amounts["9_rc5"], [4_000, 200])
		self.assertEqual(r.amounts["17"], [0, 0])
		self.assertEqual(r.notes, [])

	def test_exempt_lines(self):
		resale = lines(RESALE, Part(18, 10_000, 0, 1_800), Part(0, 3_000))
		overheads = lines(OVERHEADS, Part(18, 10_000, 0, 1_800), Part(0, 2_000))
		r = compute([resale, overheads])
		self.assertEqual(r.amounts["27"], [10_000, 1_800])
		self.assertEqual(r.amounts["29"], [3_000, 0])
		self.assertEqual(r.amounts["31"], [10_000, 1_800])
		self.assertEqual(
			[(i.name, i.category, i.base) for i in r.outside], [(overheads.name, NO_RETURN_BOX, 2_000)]
		)
		self.assertEqual(r.amounts["33"], [23_000, 3_600])
		self.assertEqual(r.notes, [])
		self.assertEqual(len(r.counted), 3)
		self.assertEqual((return_form.invoice_count(r.counted), return_form.invoice_count(r.outside)), (2, 1))

	def test_rate_without_a_category_of_the_kind_is_not_counted(self):
		invoice = lines(EU_CAPITAL, Part(18, 10_000, 1_800, 1_800), Part(12, 1_000, 120, 120), rows=(18, 18))
		r = compute([invoice])
		self.assertEqual(r.amounts["3_ic"], [10_000, 1_800])
		self.assertEqual(r.amounts["10_rc18"], [10_000, 1_800])
		self.assertEqual(len(r.notes), 1)
		self.assertIn(invoice.name, r.notes[0])
		self.assertIn("12%", r.notes[0])
		self.assertIn("not counted", r.notes[0])

	def test_exempt_line_of_a_sale_is_not_counted(self):
		r = compute([lines(MALTA_18, Part(18, 10_000, 1_800), Part(0, 500), doctype="Sales Invoice")])
		self.assertEqual(r.amounts["22"], [10_000, 1_800])
		self.assertEqual(len(r.notes), 1)
		self.assertIn("0%", r.notes[0])

	def test_category_without_rates_stays_whole(self):
		invoice = lines(EU_CUSTOMER, Part(0, 5_000), Part(18, 1_000, 180), rows=(0,), doctype="Sales Invoice")
		r = compute([invoice])
		self.assertEqual(r.amounts["1"], [6_000, 0])
		self.assertTrue(any("no categories by rate" in note for note in r.notes))

	def test_line_with_rows_of_different_rates(self):
		whole = lines(OVERHEADS, Part(None, 1_000, 0, 230), rows=(18, 5))
		r = compute([whole])
		self.assertEqual(r.entries["31"], [(whole, 1_000, 230)])
		self.assertTrue(any("VAT rows of different rates" in note for note in r.notes))
		mixed = lines(OVERHEADS, Part(18, 1_000, 0, 180), Part(None, 500, 0, 50))
		r = compute([mixed])
		self.assertEqual(r.amounts["31"], [1_000, 180])
		self.assertTrue(any("different rates" in note and "not counted" in note for note in r.notes))


class TestRounding(unittest.TestCase):
	"""Purchase VAT is the rate times the tax base of a line, exact within its box and rounded when shown; sales
	VAT is as invoiced; subtotals and boxes 17, 26 and 42 add the boxes as shown."""

	def test_purchase_vat_from_the_box_total(self):
		# Three invoices of 10.03 at 18%: 1.81 booked on each, 5.4162 on the total.
		r = compute([purchase(OVERHEADS, 1_003, input_vat=181) for _ in range(3)])
		self.assertEqual(r.tax("31"), 542)
		self.assertEqual(r.tax("33"), 542)
		self.assertEqual(r.tax("42"), -542)
		self.assertEqual(r.booked, -543)
		self.assertEqual([e[2] for e in r.entries["31"]], [181, 181, 181])

	def test_reverse_charge_from_the_box_total(self):
		r = compute([purchase(EU_SERVICES, 1_003, 181, 181, (18, 18)) for _ in range(3)])
		self.assertEqual(r.tax("3"), 542)
		self.assertEqual(r.tax("9a"), 542)
		self.assertEqual(r.tax("17"), 0)
		self.assertEqual(r.booked, 0)

	def test_subtotals_from_the_boxes_as_shown(self):
		# 1.8054 in boxes 6 and 7 each: shown 1.81 + 1.81 = 3.62, not 3.6108.
		r = compute(
			[purchase(EU_SERVICES, 1_003, 181, 181, (18, 18)), purchase(NON_EU, 1_003, 181, 181, (18, 18))]
		)
		self.assertEqual((r.tax("3"), r.tax("4")), (181, 181))
		self.assertEqual(r.tax("5"), 362)
		self.assertEqual(r.tax("12"), 362)
		self.assertEqual(r.tax("17"), 0)

	def test_box_17_from_the_boxes_as_shown(self):
		# Box 6 holds both invoices, 3.6108 shown 3.61; box 13a one, 1.81; box 17 is 3.61 - 1.81.
		r = compute(
			[purchase(PRIVATE, 1_003, 181, 0, (18, 18)), purchase(EU_SERVICES, 1_003, 181, 181, (18, 18))]
		)
		self.assertEqual(r.tax("5"), 361)
		self.assertEqual(r.tax("12"), 181)
		self.assertEqual(r.tax("17"), 180)
		self.assertEqual(r.tax("26"), 180)
		self.assertEqual(r.tax("42"), 180)
		self.assertEqual(r.booked, 181)

	def test_box_42_from_the_boxes_as_shown(self):
		# Box 17 is 3.61 - 1.81 = 1.80 and box 42 1.80 - 18.00 = -16.20; the exact values give -16.1946, shown
		# -16.19, which is the VAT booked per invoice.
		r = compute(
			[
				purchase(PRIVATE, 1_003, 181, 0, (18, 18)),
				purchase(EU_CAPITAL, 1_003, 181, 181, (18, 18)),
				purchase(OVERHEADS, 10_000, input_vat=1_800),
			]
		)
		self.assertEqual(r.tax("5"), 361)
		self.assertEqual(r.tax("12"), 181)
		self.assertEqual(r.tax("17"), 180)
		self.assertEqual(r.tax("33"), 1_800)
		self.assertEqual(r.tax("42"), -1_620)
		self.assertEqual(r.tax("payable"), -1_620)
		self.assertEqual(r.booked, -1_619)

	def test_sales_vat_as_invoiced(self):
		r = compute([sale(MALTA_18, 10_000, 1_803, 18)])
		self.assertEqual(r.tax("18"), 1_803)
		self.assertEqual(r.tax("42"), 1_803)
		self.assertEqual(r.booked, 1_803)

	def test_amount_rows_take_the_template_rate(self):
		# VAT rows holding the printed amount carry no rate; the category's template gives 18%.
		r = compute([purchase(OVERHEADS, 1_003, input_vat=181, rates=()) for _ in range(3)])
		self.assertEqual(r.tax("31"), 542)
		self.assertEqual(r.booked, -543)
		r = compute([purchase(NO_RETURN_BOX, 1_000, rates=()), purchase(OVERHEADS, 1_000, rates=())])
		self.assertEqual(r.tax("31"), 0)

	def test_mixed_rates_counted_as_booked(self):
		r = compute([purchase(OVERHEADS, 10_000, input_vat=1_234, rates=(18, 5))])
		self.assertEqual(r.tax("31"), 1_234)
		self.assertEqual(len(r.notes), 1)
		self.assertIn("as booked", r.notes[0])

	def test_shown_rounds_half_away_from_zero(self):
		self.assertEqual(return_form.shown(Fraction(1, 2)), 1)
		self.assertEqual(return_form.shown(Fraction(-1, 2)), -1)
		self.assertEqual(return_form.shown(Fraction(149, 100)), 1)


class TestPeriods(unittest.TestCase):
	def test_quarters(self):
		self.assertEqual(return_form.period_dates(2030, "Jan-Mar"), (date(2030, 1, 1), date(2030, 3, 31)))
		self.assertEqual(return_form.period_dates(2028, "Jan-Mar")[1], date(2028, 3, 31))
		self.assertEqual(return_form.period_dates(2030, "Oct-Dec"), (date(2030, 10, 1), date(2030, 12, 31)))

	def test_other_dates(self):
		dates = (date(2030, 8, 1), date(2030, 12, 31))
		self.assertEqual(return_form.period_dates(2030, return_form.OTHER_DATES, *dates), dates)
		with self.assertRaises(ValueError):
			return_form.period_dates(2030, return_form.OTHER_DATES)
		with self.assertRaises(ValueError):
			return_form.period_dates(2030, return_form.OTHER_DATES, dates[1], dates[0])
		with self.assertRaises(ValueError):
			return_form.period_dates(2030, "Q5")

	def test_labels(self):
		self.assertEqual(return_form.period_label(date(2030, 7, 1), date(2030, 9, 30)), "Jul - Sep 2030")
		self.assertEqual(
			return_form.period_label(date(2030, 8, 1), date(2030, 12, 31)), "1 Aug 2030 - 31 Dec 2030"
		)


class TestSettlement(unittest.TestCase):
	def balance(self, s: return_form.Settlement) -> int:
		return sum(s.accounts.values()) + s.settlement + s.rounding

	def test_excess_credit_with_rounding(self):
		movements = {"input": 10_000, "input_reverse": 30_000, "output": 0, "output_reverse": -35_001}
		s = return_form.settlement(movements, -5_000)
		self.assertEqual(s.computed, -4_999)
		self.assertEqual(s.accounts, {"input": -10_000, "input_reverse": -30_000, "output_reverse": 35_001})
		self.assertEqual(s.settlement, 5_000)
		self.assertEqual(s.rounding, -1)
		self.assertEqual(self.balance(s), 0)

	def test_payable_without_rounding(self):
		s = return_form.settlement({"input": 2_000, "output": -5_000}, 3_000)
		self.assertEqual(s.settlement, -3_000)
		self.assertEqual(s.rounding, 0)
		self.assertEqual(self.balance(s), 0)

	def test_reverse_charge_only(self):
		s = return_form.settlement({"input_reverse": 5_000, "output_reverse": -5_000}, 0)
		self.assertEqual(s.settlement, 0)
		self.assertEqual(s.rounding, 0)
		self.assertEqual(self.balance(s), 0)

	def test_difference_above_rounding_is_refused(self):
		with self.assertRaises(ValueError):
			return_form.settlement({"input": 1_000}, -1_000 + return_form.MAX_ROUNDING + 1)
		s = return_form.settlement({"input": 1_000}, -1_000 + return_form.MAX_ROUNDING)
		self.assertEqual(s.rounding, return_form.MAX_ROUNDING)


if __name__ == "__main__":
	unittest.main()
