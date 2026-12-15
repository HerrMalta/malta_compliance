"""Integration tests of the tax calendar on a test site (docs/tax-calendar.md): the tasks read from the VAT
registrations of a company under Article 10 and of one under Article 11, the record "Malta Declaration", the income
tax returns of a Malta Taxpayer, the report "Tax Calendar Malta", the calendar file and the number cards. The
companies and their sales are created once per site; the Malta Taxpayer is not saved. All figures and names are
invented.

Run: bench --site <test site> run-tests --module malta_compliance.tests.test_obligations_books
"""

import unittest
from datetime import date

import frappe

from malta_compliance.malta_compliance.report.tax_calendar_malta import tax_calendar_malta
from malta_compliance.obligations import books, rules
from malta_compliance.setup.company import setup_company
from malta_compliance.tests.test_recap_books import ensure_items, sale
from malta_compliance.vat import registration
from malta_compliance.vat.oss_rules import SERVICES


def run(company: str, today: date, year: int = 2026, postponed=None) -> list[rules.Task]:
	"""The tasks of the company for the year on the day, listed from 2026-01-01, without the site's settings."""
	ctx = books.context(year, today)
	ctx.list_from, ctx.days, ctx.postponed = date(2026, 1, 1), 14, postponed or []
	return rules.select(books.collect(company, ctx), year, ctx.list_from, show_done=True)


def by_kind(tasks: list[rules.Task], kind: str) -> list[rules.Task]:
	return [task for task in tasks if task.kind == kind]


class TestObligationsBooks(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		cls.company = setup_company(
			company_name="MC Test Calendar",
			abbr="VSC",
			vat_article=10,
			tax_id="MT55667788",
			fiscal_years=[2025, 2026],
			vat_registered_from="2025-07-01",
		)["company"]
		record = frappe.get_doc(registration.DOCTYPE, cls.company)
		row = registration.rows(record, registration.ARTICLE_10)[0]
		if not row.first_period_end:
			row.return_months = "3"
			row.first_period_end = "2025-12-31"
			record.save()
		cls.small = setup_company(
			company_name="MC Test Calendar Small",
			abbr="VSD",
			vat_article=11,
			tax_id="9876-5432",
			fiscal_years=[2025, 2026],
			vat_registered_from="2024-07-01",
		)["company"]
		ensure_items()
		sale("calendar q2", cls.company, "2026-05-04", "DE", {SERVICES: 800})
		frappe.db.commit()

	def declaration(self, first: str, last: str) -> str:
		existing = frappe.db.get_value(
			books.DECLARATION,
			{"kind": rules.VAT_RETURN, "company": self.company, "period_from": first, "period_to": last},
		)
		return existing or books.record_declaration(
			rules.VAT_RETURN,
			first,
			last,
			company=self.company,
			submitted_on="2026-02-10",
			reference="MC-TEST-1",
		)

	def test_vat_returns_from_the_first_period(self):
		tasks = by_kind(run(self.company, date(2026, 6, 1)), rules.VAT_RETURN)
		periods = [(task.first, task.last, task.due) for task in tasks]
		self.assertEqual(
			periods,
			[
				(date(2025, 7, 1), date(2025, 12, 31), date(2026, 2, 15)),
				(date(2026, 1, 1), date(2026, 3, 31), date(2026, 5, 15)),
				(date(2026, 4, 1), date(2026, 6, 30), date(2026, 8, 15)),
				(date(2026, 7, 1), date(2026, 9, 30), date(2026, 11, 15)),
			],
		)
		statuses = [rules.status(task, date(2026, 6, 1)) for task in tasks]
		self.assertEqual(statuses[1:], [rules.OVERDUE, rules.NOT_YET, rules.NOT_YET])
		self.assertEqual(tasks[0].prepare["filters"]["period"], "Other dates")
		self.assertEqual(tasks[1].prepare["filters"]["period"], "Jan-Mar")

	def test_declaration_marks_done(self):
		name = self.declaration("2025-07-01", "2025-12-31")
		self.assertEqual(frappe.db.get_value(books.DECLARATION, name, "due_date"), date(2026, 2, 15))
		first = by_kind(run(self.company, date(2026, 6, 1)), rules.VAT_RETURN)[0]
		self.assertTrue(first.done)
		self.assertEqual((first.declaration, first.reference), (name, "MC-TEST-1"))
		with self.assertRaises(frappe.ValidationError):
			books.record_declaration(rules.VAT_RETURN, "2025-07-01", "2025-12-31", company=self.company)

	def test_recapitulative_statement_with_supplies_only(self):
		tasks = by_kind(run(self.company, date(2026, 7, 5)), rules.RECAPITULATIVE_STATEMENT)
		self.assertEqual([(task.first, task.due) for task in tasks], [(date(2026, 4, 1), date(2026, 7, 15))])
		self.assertEqual(rules.status(tasks[0], date(2026, 7, 5)), rules.DUE_SOON)

	def test_postponed_due_date(self):
		postponed = [(rules.VAT_RETURN, date(2026, 5, 15), date(2026, 5, 22))]
		tasks = by_kind(run(self.company, date(2026, 5, 20), postponed=postponed), rules.VAT_RETURN)
		self.assertEqual(tasks[1].postponed, date(2026, 5, 22))
		self.assertEqual(rules.status(tasks[1], date(2026, 5, 20)), rules.DUE_SOON)

	def test_article_11_declaration(self):
		tasks = by_kind(run(self.small, date(2026, 3, 1)), rules.ARTICLE_11_DECLARATION)
		self.assertEqual([(task.first, task.last, task.due) for task in tasks], [
			(date(2025, 1, 1), date(2025, 12, 31), date(2026, 3, 15))
		])
		self.assertEqual(by_kind(run(self.small, date(2026, 3, 1)), rules.VAT_RETURN), [])

	def test_income_tax_returns(self):
		master = frappe.get_doc(
			{
				"doctype": "Malta Taxpayer",
				"taxpayer_name": "MC Test Calendar Person",
				"status": "Single",
				"self_occupied_from": "2024-03-01",
				"returns": [{"basis_year": "2024", "self_net_profit": 1000}],
			}
		)
		master.name = "MC Test Calendar Person"
		ctx = books.context(2026, date(2026, 7, 1))
		ctx.list_from = date(2025, 1, 1)
		tasks = books.income_tax_return_tasks(master, ctx)
		self.assertEqual([(task.first.year, task.due, task.done) for task in tasks], [
			(2024, date(2025, 6, 30), True),
			(2025, date(2026, 6, 30), False),
		])

	def test_report_and_calendar_file(self):
		self.declaration("2025-07-01", "2025-12-31")
		columns, data, message = tax_calendar_malta.execute({"company": self.company, "year": 2026})
		self.assertIn("status", [column["fieldname"] for column in columns])
		self.assertTrue(all(row["kind"] in rules.KINDS for row in data))
		self.assertIn("VAT Act art. 27(1)", message)
		books.calendar_file(self.company, 2026)
		content = frappe.response["filecontent"].decode("utf-8")
		self.assertTrue(content.startswith("BEGIN:VCALENDAR"))
		self.assertEqual(frappe.response["content_type"], "text/calendar")

	def test_number_cards(self):
		for method in (books.to_do_count, books.overdue_count):
			result = method()
			self.assertIsInstance(result["value"], int)
			self.assertEqual(result["route"], ["query-report", books.REPORT])
		for name in ("Tax Tasks To Do", "Tax Tasks Overdue"):
			self.assertTrue(frappe.db.exists("Number Card", name))
		self.assertTrue(frappe.db.exists("Workspace", "Malta Compliance"))

	def test_settings_checks(self):
		doc = frappe.get_doc(books.SETTINGS)
		doc.append(
			"postponed_due_dates",
			{"task": rules.VAT_RETURN, "due_by_law": "2026-05-15", "postponed_to": "2026-05-10"},
		)
		with self.assertRaises(frappe.ValidationError):
			doc.validate()
		doc.postponed_due_dates = []
		doc.append("online_services", {"task": rules.VAT_RETURN, "url": "https://example.org/a"})
		doc.append("online_services", {"task": rules.VAT_RETURN, "url": "https://example.org/b"})
		with self.assertRaises(frappe.ValidationError):
			doc.validate()
