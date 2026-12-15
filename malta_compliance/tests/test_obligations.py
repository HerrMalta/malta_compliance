"""Unit tests of the tax calendar rules (docs/tax-calendar.md): VAT return periods and due dates, the due dates of the
declarations, the statuses, postponed due dates, the selection of a year and the calendar file. No site needed.

Run: python -m unittest malta_compliance.tests.test_obligations
"""

import unittest
from datetime import date

from malta_compliance.obligations import rules


def task(
	kind=rules.VAT_RETURN, first=date(2026, 1, 1), last=date(2026, 3, 31), due=None, **values
) -> rules.Task:
	due = due or rules.declaration_due(kind, first, last)
	values.setdefault("possible_from", date.fromordinal(last.toordinal() + 1))
	return rules.Task(kind, "MC Test Company", f"{kind} {last.isoformat()}", first, last, due=due, **values)


class TestVatReturnPeriods(unittest.TestCase):
	def test_due_on_the_15th_of_the_second_month(self):
		self.assertEqual(rules.vat_return_due(date(2026, 3, 31)), date(2026, 5, 15))
		self.assertEqual(rules.vat_return_due(date(2026, 11, 30)), date(2027, 1, 15))
		self.assertEqual(rules.vat_return_due(date(2026, 12, 31)), date(2027, 2, 15))

	def test_first_period_set_by_the_commissioner(self):
		periods = rules.vat_return_periods(
			date(2023, 8, 1), None, 3, date(2023, 12, 31), date(2023, 1, 1), date(2024, 6, 30)
		)
		self.assertEqual(
			periods,
			[
				(date(2023, 8, 1), date(2023, 12, 31)),
				(date(2024, 1, 1), date(2024, 3, 31)),
				(date(2024, 4, 1), date(2024, 6, 30)),
			],
		)

	def test_calendar_quarters_without_a_first_day(self):
		periods = rules.vat_return_periods(None, None, 3, None, date(2026, 2, 1), date(2026, 9, 30))
		self.assertEqual(periods[0], (date(2026, 1, 1), date(2026, 3, 31)))
		self.assertEqual(periods[-1], (date(2026, 7, 1), date(2026, 9, 30)))
		self.assertEqual(len(periods), 3)

	def test_staggered_quarters(self):
		periods = rules.vat_return_periods(
			None, None, 3, date(2025, 4, 30), date(2026, 1, 1), date(2026, 12, 31)
		)
		self.assertEqual(periods[0], (date(2025, 11, 1), date(2026, 1, 31)))
		self.assertEqual(periods[-1], (date(2026, 8, 1), date(2026, 10, 31)))

	def test_months_cut_at_the_registration(self):
		periods = rules.vat_return_periods(
			date(2026, 2, 10), date(2026, 4, 20), 1, None, date(2026, 1, 1), date(2026, 12, 31)
		)
		self.assertEqual(
			periods,
			[
				(date(2026, 2, 10), date(2026, 2, 28)),
				(date(2026, 3, 1), date(2026, 3, 31)),
				(date(2026, 4, 1), date(2026, 4, 20)),
			],
		)

	def test_twelve_months(self):
		periods = rules.vat_return_periods(None, None, 12, None, date(2025, 1, 1), date(2026, 12, 31))
		self.assertEqual(
			periods, [(date(2025, 1, 1), date(2025, 12, 31)), (date(2026, 1, 1), date(2026, 12, 31))]
		)

	def test_unknown_length(self):
		with self.assertRaises(ValueError):
			rules.vat_return_periods(None, None, 2, None, date(2026, 1, 1), date(2026, 12, 31))


class TestDueDates(unittest.TestCase):
	def test_declarations(self):
		q4 = (date(2026, 10, 1), date(2026, 12, 31))
		self.assertEqual(rules.declaration_due(rules.VAT_RETURN, *q4), date(2027, 2, 15))
		self.assertEqual(rules.declaration_due(rules.RECAPITULATIVE_STATEMENT, *q4), date(2027, 1, 15))
		self.assertEqual(rules.declaration_due(rules.OSS_RETURN, *q4), date(2027, 1, 31))
		year = (date(2026, 1, 1), date(2026, 12, 31))
		self.assertEqual(rules.declaration_due(rules.ARTICLE_11_DECLARATION, *year), date(2027, 3, 15))
		self.assertEqual(rules.declaration_due(rules.ARTICLE_12_DECLARATION, *year), date(2027, 3, 15))
		self.assertEqual(rules.declaration_due(rules.INCOME_TAX_RETURN, *year), date(2027, 6, 30))
		with self.assertRaises(ValueError):
			rules.declaration_due(rules.PROVISIONAL_TAX, *year)


class TestStatus(unittest.TestCase):
	def test_statuses(self):
		item = task()
		self.assertEqual(rules.status(item, date(2026, 3, 31)), rules.NOT_YET)
		self.assertEqual(rules.status(item, date(2026, 4, 1)), rules.OPEN)
		self.assertEqual(rules.status(item, date(2026, 5, 1)), rules.DUE_SOON)
		self.assertEqual(rules.status(item, date(2026, 5, 15)), rules.DUE_SOON)
		self.assertEqual(rules.status(item, date(2026, 5, 16)), rules.OVERDUE)
		self.assertEqual(rules.status(item, date(2026, 4, 30), 15), rules.DUE_SOON)
		item.done = True
		self.assertEqual(rules.status(item, date(2026, 6, 1)), rules.DONE)

	def test_postponed_due_date(self):
		item = task(kind=rules.INCOME_TAX_RETURN, first=date(2025, 1, 1), last=date(2025, 12, 31))
		rows = [
			(rules.INCOME_TAX_RETURN, date(2026, 6, 30), date(2026, 7, 31)),
			(rules.VAT_RETURN, date(2026, 6, 30), date(2026, 8, 31)),
		]
		item.postponed = rules.postponement(rows, item.kind, item.due)
		self.assertEqual(item.postponed, date(2026, 7, 31))
		self.assertEqual(rules.status(item, date(2026, 7, 10)), rules.OPEN)
		self.assertEqual(rules.status(item, date(2026, 8, 1)), rules.OVERDUE)
		self.assertIsNone(rules.postponement(rows, rules.OSS_RETURN, date(2026, 6, 30)))

	def test_counts(self):
		items = [task(), task(first=date(2026, 4, 1), last=date(2026, 6, 30)), task(done=True)]
		found = rules.counts(items, date(2026, 5, 20), 14)
		self.assertEqual((found[rules.OVERDUE], found[rules.NOT_YET], found[rules.DONE]), (1, 1, 1))


class TestSelection(unittest.TestCase):
	def setUp(self):
		self.q4 = task(first=date(2025, 10, 1), last=date(2025, 12, 31))
		self.q3 = task(first=date(2025, 7, 1), last=date(2025, 9, 30))
		self.q1 = task(done=True)
		self.q4_next = task(first=date(2026, 10, 1), last=date(2026, 12, 31))

	def test_due_in_the_year_and_earlier_open(self):
		shown = rules.select(
			[self.q4_next, self.q1, self.q4, self.q3], 2026, date(2025, 1, 1), show_done=False
		)
		self.assertEqual(shown, [self.q3, self.q4])

	def test_done_and_list_from(self):
		shown = rules.select(
			[self.q4_next, self.q1, self.q4, self.q3], 2026, date(2026, 1, 1), show_done=True
		)
		self.assertEqual(shown, [self.q4, self.q1])

	def test_earlier_done_not_shown(self):
		self.q3.done = True
		shown = rules.select([self.q3, self.q4], 2026, date(2025, 1, 1), show_done=True)
		self.assertEqual(shown, [self.q4])


class TestCalendarFile(unittest.TestCase):
	def test_events(self):
		items = [task(), task(kind=rules.OSS_RETURN)]
		items[0].label = "VAT return Jan - Mar 2026, with a comma; and a semicolon " + "x" * 80
		text = rules.ics(items, "20261214T120000Z", 14, lambda item: "Line one\nLine two")
		self.assertTrue(text.startswith("BEGIN:VCALENDAR\r\n"))
		self.assertTrue(text.endswith("END:VCALENDAR\r\n"))
		self.assertEqual(text.count("BEGIN:VEVENT"), 2)
		self.assertIn("DTSTART;VALUE=DATE:20260515", text)
		self.assertIn("DTEND;VALUE=DATE:20260516", text)
		self.assertIn("DTSTART;VALUE=DATE:20260430", text)
		self.assertIn("TRIGGER:-P14D", text)
		self.assertIn("2026\\, with a comma\\; and", text.replace("\r\n ", ""))
		self.assertIn("Line one\\nLine two", text)
		for line in text.split("\r\n"):
			self.assertLessEqual(len(line.encode("utf-8")), 75)


if __name__ == "__main__":
	unittest.main()
