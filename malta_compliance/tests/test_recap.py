"""Tests of the recapitulative statement (docs/recapitulative-statement.md): the rule register, the lines by Member
State, triangular trade and VAT number, credit notes, the checks of a line, the threshold of goods for a quarterly
statement and the upload files. All figures and names are invented. The modules under test import no Frappe, so
the tests also run without a site.

Run: bench --site <test site> run-tests --module malta_compliance.tests.test_recap
  or: python -m unittest malta_compliance.tests.test_recap
"""

import unittest
from datetime import date

from malta_compliance.tax.rules import NotCovered
from malta_compliance.vat import recap, recap_rules
from malta_compliance.vat.recap import CallOff, Supply

BOX_1 = recap_rules.ARTICLE_10_CATEGORY
OUTSIDE = "VAT Box 2 Supply outside Malta"
AT, BE, DE = "ATU12345678", "BE0123456789", "DE222222222"
ART_11 = recap_rules.ARTICLE_11_CATEGORIES[0]
_numbers = iter(range(1, 100000))


def sale(
	on: str,
	vat: str,
	party: str = "Alpha GmbH",
	goods: float = 0,
	services: float = 0,
	category: str | None = BOX_1,
	triangular: bool = False,
) -> Supply:
	return Supply(
		"Sales Invoice",
		f"SINV-{next(_numbers):05d}",
		date.fromisoformat(on),
		recap_rules.normalize(vat),
		party,
		round(goods * 100),
		round(services * 100),
		category,
		triangular,
	)


def quarter(supplies, year: int = 2026, period: str = "Q3", call_offs=()) -> recap.Statement:
	first, last, quarterly = recap_rules.period_bounds(year, period)
	return recap.compute(list(supplies), list(call_offs), first, last, quarterly)


class TestRules(unittest.TestCase):
	def test_versions(self):
		with self.assertRaises(NotCovered):
			recap_rules.statement_rule(date(2009, 12, 31))
		until_2024 = recap_rules.statement_rule(date(2024, 12, 31))
		self.assertIn(ART_11, until_2024.categories)
		self.assertIn(recap_rules.ARTICLE_11, until_2024.registrations)
		from_2025 = recap_rules.statement_rule(date(2025, 1, 1))
		self.assertEqual(from_2025.categories, (BOX_1,))
		self.assertEqual(from_2025.registrations, (recap_rules.ARTICLE_10,))
		self.assertEqual(from_2025.goods_threshold, 50000)

	def test_penalty(self):
		early, late = recap_rules.late_statement(date(2023, 4, 3)), recap_rules.late_statement(date(2023, 4, 4))
		self.assertEqual((early.per_month, early.maximum), (10, 120))
		self.assertEqual((late.per_month, late.maximum), (50, 600))
		with self.assertRaises(NotCovered):
			recap_rules.late_statement(date(2009, 12, 15))

	def test_periods_and_due_dates(self):
		self.assertEqual(recap_rules.period_bounds(2026, "Q3"), (date(2026, 7, 1), date(2026, 9, 30), True))
		self.assertEqual(recap_rules.period_bounds(2024, "February"), (date(2024, 2, 1), date(2024, 2, 29), False))
		with self.assertRaises(ValueError):
			recap_rules.period_bounds(2026, "Q5")
		self.assertEqual(recap_rules.due_date(date(2026, 9, 30)), date(2026, 10, 15))
		self.assertEqual(recap_rules.due_date(date(2026, 12, 31)), date(2027, 1, 15))
		self.assertEqual(recap_rules.period_label(2026, "Q3"), "July - September (Quarter 3) 2026")
		self.assertEqual(recap_rules.period_label(2026, "March"), "March 2026")

	def test_vat_numbers(self):
		self.assertEqual(recap_rules.normalize(" de 123.456-789 "), "DE123456789")
		self.assertEqual(recap_rules.prefix("DE123456789"), "DE")
		self.assertEqual(recap_rules.prefix("123456789"), "")
		self.assertTrue(recap_rules.is_member_state("EL", date(2026, 1, 1)))
		self.assertFalse(recap_rules.is_member_state("GR", date(2026, 1, 1)))
		self.assertFalse(recap_rules.is_member_state("MT", date(2026, 1, 1)))
		self.assertFalse(recap_rules.is_member_state("CH", date(2026, 1, 1)))
		self.assertTrue(recap_rules.is_member_state("GB", date(2020, 12, 31)))
		self.assertFalse(recap_rules.is_member_state("GB", date(2021, 1, 1)))
		self.assertFalse(recap_rules.is_member_state("XI", date(2020, 12, 31)))
		self.assertTrue(recap_rules.is_member_state("XI", date(2021, 1, 1)))
		self.assertFalse(recap_rules.is_member_state("HR", date(2013, 6, 30)))
		self.assertEqual(recap_rules.country_name("EL"), "Greece")

	def test_review_warning(self):
		self.assertIsNone(recap_rules.review_warning(recap_rules.REVIEWED_UP_TO))
		self.assertIn("reviewed up to", recap_rules.review_warning(recap_rules.REVIEWED_UP_TO + 1))


class TestStatement(unittest.TestCase):
	def test_lines_per_vat_number(self):
		result = quarter(
			[
				sale("2026-07-02", "DE 222 222 222", "Beta AG", services=1000),
				sale("2026-08-03", "DE222222222", "Beta AG Berlin", services=250.5),
				sale("2026-09-30", "FR11111111111", "Gamma SAS", goods=400, services=60),
				sale("2026-06-30", "DE222222222", "Beta AG", services=999),
				sale("2026-10-01", "DE222222222", "Beta AG", services=999),
			]
		)
		self.assertEqual([line.vat_number for line in result.lines], ["DE222222222", "FR11111111111"])
		beta, gamma = result.lines
		self.assertEqual((beta.goods, beta.services, beta.name), (0, 125050, "Beta AG Berlin"))
		self.assertEqual((beta.country, beta.number, beta.triangular), ("Germany", "222222222", False))
		self.assertEqual((gamma.goods, gamma.services), (40000, 6000))
		self.assertEqual((result.goods, result.services), (40000, 131050))
		self.assertEqual(len(result.file_lines), 2)
		self.assertEqual(result.due, date(2026, 10, 15))
		self.assertEqual((result.penalty.per_month, result.penalty.maximum), (50, 600))

	def test_triangular_goods_form_their_own_line(self):
		result = quarter(
			[
				sale("2026-07-10", "AT U12345678", "Delta GmbH", goods=700, services=30, triangular=True),
				sale("2026-07-11", "ATU12345678", "Delta GmbH", goods=100),
			]
		)
		lines = [(line.triangular, line.goods, line.services) for line in result.lines]
		self.assertEqual(lines, [(False, 10000, 3000), (True, 70000, 0)])

	def test_triangular_sale_of_another_category_is_listed(self):
		result = quarter([sale("2026-07-10", AT, goods=50, category=OUTSIDE, triangular=True)])
		self.assertEqual(len(result.lines), 1)
		self.assertTrue(result.lines[0].triangular)
		not_listed = quarter([sale("2026-07-10", AT, goods=50, category=OUTSIDE)])
		self.assertEqual(not_listed.lines, [])
		self.assertEqual(len(not_listed.not_counted), 1)

	def test_credit_notes(self):
		reduced = quarter([sale("2026-07-01", BE, services=500), sale("2026-08-01", BE, services=-200)])
		self.assertEqual(reduced.lines[0].services, 30000)
		self.assertTrue(reduced.lines[0].in_file)
		negative = quarter([sale("2026-08-01", BE, services=-200)])
		self.assertFalse(negative.lines[0].in_file)
		self.assertIn("negative", negative.lines[0].problems[0])
		self.assertEqual((negative.goods, negative.services), (0, 0))
		cancelled = quarter([sale("2026-07-01", BE, services=200), sale("2026-07-20", BE, services=-200)])
		self.assertEqual(cancelled.lines, [])
		self.assertEqual([line.vat_number for line in cancelled.cancelled], [BE])

	def test_line_problems(self):
		result = quarter(
			[
				sale("2026-07-01", "", "No Number Ltd", services=10),
				sale("2026-07-01", "", "Other Ltd", services=10),
				sale("2026-07-01", "123456789", "No Prefix", services=10),
				sale("2026-07-01", "GB123456789", "British Ltd", services=10),
				sale("2026-07-01", "XI123456789", "Belfast Ltd", goods=10, services=10),
				sale("2026-07-01", "NL123456789B0123", "Long Number BV", services=10),
			]
		)
		self.assertEqual(result.file_lines, [])
		self.assertEqual(len(result.lines), 6)
		problems = {line.name: " ".join(line.problems) for line in result.lines}
		self.assertIn("No VAT identification number", problems["No Number Ltd"])
		self.assertIn("No VAT identification number", problems["Other Ltd"])
		self.assertIn("no country prefix", problems["No Prefix"])
		self.assertIn("not the prefix of a Member State", problems["British Ltd"])
		self.assertIn("goods only", problems["Belfast Ltd"])
		self.assertIn("more than 14 characters", problems["Long Number BV"])
		goods_only = quarter([sale("2026-07-01", "XI123456789", "Belfast Ltd", goods=10)])
		self.assertTrue(goods_only.lines[0].in_file)

	def test_article_11_services_until_2024(self):
		in_2024 = quarter([sale("2024-07-01", "DE222222222", services=100, category=ART_11)], 2024)
		self.assertEqual(len(in_2024.file_lines), 1)
		in_2025 = quarter([sale("2025-07-01", "DE222222222", services=100, category=ART_11)], 2025)
		self.assertEqual(in_2025.lines, [])
		self.assertEqual(len(in_2025.not_counted), 1)

	def test_transfers_and_call_off_stock(self):
		transfer = Supply(
			"Malta Recapitulative Entry", "MC-RS-00001", date(2026, 8, 1), "IT01234567890", "Own Co", 150000, 0
		)
		call_offs = [
			CallOff("MC-RS-00002", date(2026, 8, 2), "ES12345678Z", "Epsilon SL"),
			CallOff("MC-RS-00003", date(2026, 10, 2), "ES12345678Z", "Epsilon SL"),
		]
		result = quarter([transfer], call_offs=call_offs)
		lines = [(line.vat_number, line.goods) for line in result.file_lines]
		self.assertEqual(lines, [("IT01234567890", 150000)])
		self.assertEqual([c.name for c in result.call_offs], ["MC-RS-00002"])

	def test_monthly_period(self):
		result = quarter([sale("2026-02-10", DE, goods=10), sale("2026-03-01", DE, goods=20)], 2026, "February")
		self.assertEqual(result.lines[0].goods, 1000)
		self.assertIsNone(result.basis)
		self.assertEqual(result.due, date(2026, 3, 15))


class TestThreshold(unittest.TestCase):
	def test_quarterly_allowed_up_to_the_threshold(self):
		result = quarter([sale("2026-04-15", DE, goods=50000), sale("2026-07-15", DE, goods=50000)])
		self.assertTrue(result.basis.allowed)

	def test_preceding_quarter_above_the_threshold(self):
		result = quarter([sale("2025-10-15", DE, goods=50000.01), sale("2026-07-15", DE, goods=10)])
		self.assertFalse(result.basis.allowed)
		self.assertEqual(result.basis.exceeded, ("Q4.2025", 5000001))
		self.assertIsNone(result.basis.months_due)
		older = quarter([sale("2025-06-30", DE, goods=60000), sale("2026-07-15", DE, goods=10)])
		self.assertTrue(older.basis.allowed)

	def test_threshold_exceeded_within_the_quarter(self):
		result = quarter(
			[
				sale("2026-01-10", "DE222222222", goods=30000),
				sale("2026-02-10", "DE222222222", goods=20000.01),
				sale("2026-03-10", "DE222222222", goods=5000),
			],
			2026,
			"Q1",
		)
		self.assertFalse(result.basis.allowed)
		self.assertEqual(result.basis.exceeded, ("February 2026", 5000001))
		self.assertEqual(result.basis.months_due, ("February 2026", date(2026, 3, 15)))

	def test_services_do_not_count(self):
		result = quarter([sale("2026-07-10", "DE222222222", services=90000)])
		self.assertTrue(result.basis.allowed)


class TestFiles(unittest.TestCase):
	def statement(self) -> recap.Statement:
		return quarter(
			[
				sale("2026-07-02", "DE222222222", "Beta AG", services=34316.45),
				sale("2026-07-03", "ATU12345678", "Delta GmbH", goods=500, triangular=True),
				sale("2026-07-04", "CZ1234567890", "Jiří Novák", services=69),
				sale("2026-07-05", "", "No Number Ltd", services=1),
			]
		)

	def test_amounts_and_names(self):
		self.assertEqual(recap.amount(5000045), "50000.45")
		self.assertEqual(recap.amount(0), "0.00")
		self.assertEqual(recap.amount(5), "0.05")
		self.assertEqual(recap.file_name("Jiří Novák"), "JIRI NOVAK")
		self.assertEqual(recap.file_name("Straße | Partner  GmbH"), "STRASSE PARTNER GMBH")
		self.assertEqual(recap.file_name("Ħal Għargħur Ltd"), "HAL GHARGHUR LTD")
		self.assertEqual(len(recap.file_name("A" * 70)), 60)

	def test_pipe_file(self):
		self.assertEqual(
			recap.pipe_file(self.statement()),
			"1|ATU12345678|DELTA GMBH|500.00|0.00\r\n"
			"0|CZ1234567890|JIRI NOVAK|0.00|69.00\r\n"
			"0|DE222222222|BETA AG|0.00|34316.45\r\n",
		)

	def test_xml_file(self):
		text = recap.xml_file(self.statement())
		self.assertTrue(text.startswith('<?xml version="1.0" encoding="UTF-8"?>\r\n<erecap '))
		self.assertIn('xsi:noNamespaceSchemaLocation="erecap.xsd"', text)
		self.assertEqual(text.count("<application>"), 3)
		self.assertIn(
			"  <application>\r\n"
			"    <triangulartrade>0</triangulartrade>\r\n"
			"    <customervatno>DE222222222</customervatno>\r\n"
			"    <customername>BETA AG</customername>\r\n"
			"    <totalgoods>0.00</totalgoods>\r\n"
			"    <totalservices>34316.45</totalservices>\r\n"
			"  </application>\r\n",
			text,
		)
		self.assertIn("&amp;", recap.xml_file(quarter([sale("2026-07-02", "DE222222222", "A & B GmbH", services=1)])))
		self.assertTrue(text.endswith("</erecap>\r\n"))


if __name__ == "__main__":
	unittest.main()
