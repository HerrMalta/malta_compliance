"""Integration tests of credit notes and debit notes, of the return of the Union scheme by line and of booked sales
after a change of their customer or Item (docs/place-of-supply.md, docs/oss.md, docs/vat-articles-11-12.md).

The companies, Items and customers are those of test_sale_books. Every invoice, and every change of a registration,
an Item or a customer, is rolled back at the end of its test. All figures and names are invented.
Run: bench --site <test site> run-tests --module malta_compliance.tests.test_corrections
"""

import unittest
from datetime import date

import frappe
from erpnext.controllers.sales_and_purchase_return import make_return_doc

from malta_compliance.malta_compliance.report.oss_return_malta import oss_return_malta
from malta_compliance.malta_compliance.report.place_of_supply_threshold_malta import (
	place_of_supply_threshold_malta,
)
from malta_compliance.malta_compliance.report.vat_declaration_article_11_malta import (
	vat_declaration_article_11_malta,
)
from malta_compliance.malta_compliance.report.vat_return_malta import vat_return_malta
from malta_compliance.obligations import books as obligation_books
from malta_compliance.patches.v0_5 import place_of_supply as patch
from malta_compliance.setup.vat import (
	AS_INVOICED_FIELD,
	CUSTOMER_COUNTRY_FIELD,
	DISPATCHED_FIELD,
	PLACE_COUNTRY_FIELD,
	SERVICE_RULE_FIELD,
	SPECIAL_GOODS_FIELD,
	STORED_COUNTRY_FIELD,
	STORED_FACTS,
	SUPPLY_KIND_FIELD,
	TRANSPORT_END_FIELD,
	TRIANGULAR_FIELD,
	VIRTUAL_FIELD,
)
from malta_compliance.tests import test_sale_books as base
from malta_compliance.tests import test_vat_registration as purchases
from malta_compliance.tests.test_sale_books import (
	ASSET_ITEM,
	BOX_1,
	CAPITAL_ASSET,
	COURSE,
	GOODS_ITEM,
	MALTA_18,
	PLAIN,
	SALE_OF_GOODS,
	SERVICE,
	SERVICES_11,
	UNION,
	ZERO,
	ZERO_TEMPLATE,
	ensure_asset,
	ensure_customer,
	invoice,
	limited_user,
	rolled_back,
	submitted,
)
from malta_compliance.vat import (
	books,
	declaration,
	declaration_books,
	oss_books,
	recap_books,
	registration,
	rules,
	sale,
	settlement,
)
from malta_compliance.vat.oss_rules import GOODS, IMMOVABLE, LONG_HIRE, MARGIN, SERVICES, TBE

OUTSIDE = "VAT Box 2 Supply outside Malta"
UNION_GOODS = "VAT Box 2 Goods distance sales Union scheme"
UNION_11 = "VAT Art 11 Box 2 Services Union scheme"
EU_SERVICES_12 = "VAT Art 12 EU services 18%"
ELECTRONIC = {SUPPLY_KIND_FIELD: TBE}
IN_ITALY = {PLACE_COUNTRY_FIELD: "Italy"}


def note_of(name: str, on: str, submit: bool = True, **values):
	"""A credit note of a submitted invoice, made as the button Return / Credit Note makes it."""
	doc = make_return_doc("Sales Invoice", name)
	doc.update({"set_posting_time": 1, "posting_date": on, "due_date": on, "payment_schedule": [], **values})
	doc.insert()
	if submit:
		doc.submit()
	return doc


def union_invoice(tag: str, company: str, on: str, customer: str, category: str, items: list, rate, **extra):
	"""The name of a submitted invoice of the Union scheme with its VAT row at the rate."""
	doc = invoice(tag, company, on, customer, category, items, **extra)
	doc.taxes[0].rate = rate
	doc.save()
	doc.submit()
	return doc.name


def set_periods(company: str, *periods) -> None:
	"""Replaces the registrations of the company by (article, first day, last day or None) and removes its option for
	goods."""
	record = registration.get(company)
	number = record.registrations[0].registration_number
	record.set("registrations", [])
	for article, first, last in periods:
		record.append(
			"registrations",
			{"article": article, "registration_number": number, "from_date": first, "to_date": last},
		)
	record.goods_option_notified = record.goods_option_from = None
	record.flags.ignore_validate = True
	record.save()


def return_rows(company: str, year: int, quarter: str, key: str = "supply") -> list[tuple]:
	"""(Member State, rate, net, VAT) of the supplies, or (Member State, label, VAT) of the rows with another key, in
	the report "OSS Return Malta"."""
	_columns, rows, _note = oss_return_malta.execute({"company": company, "year": year, "quarter": quarter})
	return [
		(row["state"], row["rate"], row["base"], row["vat"])
		if key == "supply"
		else (row["state"], row["line"], row["vat"])
		for row in rows
		if row.get("key") == key
	]


def return_note(company: str, year: int, quarter: str) -> str:
	return oss_return_malta.execute({"company": company, "year": year, "quarter": quarter})[2]


def threshold_row(company: str, year: int, name: str) -> dict:
	"""The row of the invoice in the report "Place of Supply Threshold Malta"."""
	_columns, rows, _note = place_of_supply_threshold_malta.execute(
		{"company": company, "year": year, "show_invoices": 1}
	)
	return next(row for row in rows if row.get("voucher_no") == name)


def turnover(company: str, year: int) -> tuple[float, str]:
	"""The turnover of the calendar year and its status in the report "VAT Declaration Article 11 Malta"."""
	_columns, rows, _note = vat_declaration_article_11_malta.execute({"company": company, "year": year})
	row = next(row for row in rows if row.get("key") == f"turnover_{year}-12-31")
	return row["amount"], row["status"]


def sold(company: str, year: int, name: str) -> declaration.Document:
	found = declaration_books.documents(company, date(year, 1, 1), date(year, 12, 31))
	return next(document for document in found if document.name == name)


def without_stored_facts(name: str) -> None:
	"""Empties the facts written by the submission on the rows of an invoice, as on one submitted before the fields
	existed."""
	frappe.db.set_value("Sales Invoice Item", {"parent": name}, dict.fromkeys(STORED_FACTS.values()))


def stored_country(name: str) -> str | None:
	return frappe.db.get_value("Sales Invoice", name, STORED_COUNTRY_FIELD)


class TestCorrections(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		base.TestSaleBooks.setUpClass.__func__(cls)
		cls.assets = base.assets_company()

	def setUp(self):
		frappe.set_user("Administrator")

	def stopped(self, doc) -> str:
		"""The message of the stopped submission."""
		frappe.db.savepoint("mc_stopped")
		with self.assertRaises(frappe.ValidationError) as caught:
			doc.submit()
		frappe.db.rollback(save_point="mc_stopped")
		return str(caught.exception)

	def from_article_11_to_10(self) -> None:
		set_periods(
			self.company,
			(registration.ARTICLE_11, "2025-01-01", "2026-02-28"),
			(registration.ARTICLE_10, "2026-03-01", None),
		)

	def test_credit_note_after_the_change_to_article_10(self):
		with rolled_back():
			self.from_article_11_to_10()
			original = submitted(
				"c1", self.company, "2026-02-01", self.consumer, SERVICES_11, [(SERVICE, 100)]
			)
			wrong = note_of(original, "2026-04-02", submit=False, tax_category=MALTA_18)
			self.assertIn(
				f"the invoice corrects {original}, which has the tax category {SERVICES_11}",
				self.stopped(wrong),
			)
			credit = note_of(original, "2026-04-01")
			self.assertEqual((credit.tax_category, credit.base_total_taxes_and_charges), (SERVICES_11, 0))
			row = threshold_row(self.company, 2026, credit.name)
			self.assertEqual((row["expected"], row["check"]), (SERVICES_11, "ok"))

	def test_vat_return_after_the_change_to_article_10(self):
		"""A credit note with an Article 11 category in an Article 10 period stands outside the return and leaves the
		settlement possible; without that category on its original it is an invoice without a category."""
		with rolled_back():
			self.from_article_11_to_10()
			original = submitted(
				"v1", self.company, "2026-02-01", self.consumer, SERVICES_11, [(SERVICE, 100)]
			)
			submitted("v2", self.company, "2026-10-05", self.consumer, MALTA_18, [(SERVICE, 200)])
			credit = note_of(original, "2026-10-06").name
			filters = {"company": self.company, "year": 2026, "period": "Oct-Dec"}
			_columns, rows, note = vat_return_malta.execute(frappe._dict(filters))
			by_key = {row["key"]: row for row in rows if row["key"]}
			self.assertEqual((by_key["18"]["base"], by_key["18"]["tax"]), (200, 36))
			self.assertIn(f"one of a registration under Article 11 or Article 12: {credit}.", note)
			self.assertNotIn("without a VAT category of the return", note)
			entry = settlement.create_settlement(filters, 36)
			self.assertEqual(frappe.db.get_value("Journal Entry", entry, "total_debit"), 36)
			frappe.db.set_value("Sales Invoice", original, "tax_category", MALTA_18)
			data = books.vat_return(self.company, date(2026, 10, 1), date(2026, 12, 31))
			self.assertEqual([i.name for i in data.result.unknown], [credit])

	def test_credit_note_after_the_start_of_the_union_scheme(self):
		with rolled_back():
			set_periods(
				self.company,
				(registration.ARTICLE_10, "2025-01-01", None),
				(registration.UNION_SCHEME, "2026-04-01", None),
			)
			abroad = {PLACE_COUNTRY_FIELD: "Germany"}
			original = submitted(
				"u1", self.company, "2026-02-01", self.consumer, OUTSIDE, [(COURSE, 100)], **abroad
			)
			credit = note_of(original, "2026-05-01").name
			row = threshold_row(self.company, 2026, credit)
			self.assertEqual((row["place"], row["expected"]), ("DE", OUTSIDE))
			self.assertEqual(row["check"], "VAT of DE due there: no registration under the Union scheme")
			self.assertEqual(return_rows(self.company, 2026, "Q2"), [])
			later = invoice(
				"u2", self.company, "2026-05-01", self.consumer, OUTSIDE, [(COURSE, 100)], **abroad
			)
			self.assertIn(f"expected tax category {UNION}", self.stopped(later))

	def test_credit_note_of_an_older_streamed_course(self):
		with rolled_back():
			set_periods(self.company, (registration.ARTICLE_10, "2023-01-01", None))
			streamed = {VIRTUAL_FIELD: 1}
			original = submitted(
				"s1", self.company, "2024-06-01", self.consumer, MALTA_18, [(COURSE, 100)], **streamed
			)
			answer = oss_books.place_of_supply(
				self.company, "2026-05-01", SERVICES, "DE", net=-100, against=original
			)
			self.assertEqual((answer["where"], answer["categories"]), ("MT", [MALTA_18]))
			credit = note_of(original, "2026-05-01").name
			row = threshold_row(self.company, 2026, credit)
			self.assertEqual((row["place"], row["expected"], row["check"]), ("Malta", MALTA_18, "ok"))

	def test_credit_note_of_an_opening_invoice(self):
		"""An opening invoice decides the place of its credit note and is no sale of the year."""
		with rolled_back():
			items = [(SERVICE, 200, ELECTRONIC)]
			original = submitted("op1", self.company, "2026-02-01", self.consumer, MALTA_18, items)
			credit = note_of(original, "2026-03-01").name
			frappe.db.set_value("Sales Invoice", original, "is_opening", "Yes")
			seller = oss_books.seller(self.company, 2026)[0]
			self.assertIn(original, [line.invoice for line in seller.originals])
			sales = [line.invoice for line in seller.lines]
			self.assertEqual((sales.count(original), sales.count(credit)), (0, 1))
			self.assertEqual(threshold_row(self.company, 2026, credit)["check"], "ok")

	def test_credit_note_below_the_threshold_of_its_year(self):
		"""An electronic service of 2024 below the threshold, credited after the threshold is exceeded in 2026: the
		original decides, with and without a tax category."""
		for company, article, malta, union in (
			(self.company, registration.ARTICLE_10, MALTA_18, UNION),
			(self.assets, registration.ARTICLE_11, SERVICES_11, UNION_11),
		):
			with self.subTest(company=company), rolled_back():
				set_periods(
					company,
					(article, "2023-01-01", None),
					(registration.UNION_SCHEME, "2023-01-01", None),
				)
				booked = oss_books.place_of_supply(company, "2024-06-10", TBE, "DE", net=0)["threshold"]
				old = submitted(
					"t1", company, "2024-06-10", self.consumer, malta, [(SERVICE, 200, ELECTRONIC)]
				)
				union_invoice(
					"t2", company, "2026-02-01", self.consumer, union, [(SERVICE, 10500, ELECTRONIC)], 19
				)
				wrong = note_of(old, "2026-03-02", submit=False, tax_category=union)
				self.assertIn(f"which has the tax category {malta}", self.stopped(wrong))
				frappe.db.set_value("Sales Invoice", old, "tax_category", None)
				wrong.reload()
				self.assertIn(f"expected tax category {malta}", self.stopped(wrong))
				wrong.reload()
				wrong.tax_category = malta
				sale.check_submission(wrong)
				frappe.db.set_value("Sales Invoice", old, "tax_category", malta)
				credit = note_of(old, "2026-03-01")
				self.assertEqual(credit.tax_category, malta)
				self.assertEqual(threshold_row(company, 2026, credit.name)["check"], "ok")
				for category in (malta, None):
					frappe.db.set_value("Sales Invoice", old, "tax_category", category)
					answer = oss_books.place_of_supply(
						company, "2026-03-01", TBE, "DE", net=-200, against=old
					)
					self.assertEqual((answer["where"], answer["categories"][0]), ("MT", malta))
					self.assertEqual(
						(answer["threshold"]["year"], answer["threshold"]["total"]),
						(2024, booked["total"] + 200),
					)
					self.assertFalse(answer["threshold"]["exceeded"])
				own = oss_books.place_of_supply(company, "2026-03-01", TBE, "DE", net=200)
				self.assertEqual(own["where"], "DE")

	def test_original_without_category_before_the_registration(self):
		with rolled_back():
			set_periods(self.company, (registration.ARTICLE_10, "2026-03-01", None))
			original = submitted("n1", self.company, "2026-02-01", self.consumer, None, [(SERVICE, 100)])
			credit = note_of(original, "2026-04-01").name
			self.assertEqual(
				threshold_row(self.company, 2026, credit)["check"],
				"category not checked: no registration under Article 10 or Article 11",
			)
			later = invoice("n2", self.company, "2026-04-01", self.consumer, None, [(SERVICE, 100)])
			self.assertIn("The invoice has no tax category", self.stopped(later))

	def test_credit_note_after_the_end_of_the_registration(self):
		with rolled_back():
			set_periods(self.company, (registration.ARTICLE_10, "2025-01-01", "2026-03-31"))
			original = submitted("e1", self.company, "2026-02-01", self.consumer, MALTA_18, [(SERVICE, 100)])
			wrong = note_of(original, "2026-04-01", submit=False, tax_category=OUTSIDE)
			self.assertIn(f"which has the tax category {MALTA_18}", self.stopped(wrong))
			wrong.reload()
			wrong.tax_category = MALTA_18
			wrong.submit()

	def test_original_marked_tax_as_invoiced(self):
		user = limited_user(self.company, self.consumer)
		with rolled_back():
			marked = {AS_INVOICED_FIELD: 1}
			original = submitted(
				"a1", self.company, "2026-03-01", self.consumer, BOX_1, [(SERVICE, 100)], **marked
			)
			credit = note_of(original, "2026-04-01", **{AS_INVOICED_FIELD: 0})
			row = threshold_row(self.company, 2026, credit.name)
			self.assertEqual((row["expected"], row["check"]), (BOX_1, "ok"))
			frappe.db.set_value("Sales Invoice", credit.name, "tax_category", MALTA_18)
			row = threshold_row(self.company, 2026, credit.name)
			self.assertEqual(row["expected"], BOX_1)
			message = f"category does not fit; expected {BOX_1}, the category of "
			self.assertEqual(row["check"], message + original)
			frappe.db.set_value("Sales Invoice", original, "customer", self.business)
			frappe.set_user(user)
			row = threshold_row(self.company, 2026, credit.name)
			self.assertEqual(row["check"], message + "the invoice it corrects")

	def test_debit_note_has_the_treatment_of_its_original(self):
		with rolled_back():
			original = union_invoice(
				"d1", self.company, "2026-06-10", self.consumer, UNION, [(COURSE, 100)], 22, **IN_ITALY
			)
			corrects = {"is_debit_note": 1, "return_against": original}
			raised = union_invoice(
				"d2", self.company, "2026-08-10", self.consumer, UNION, [(COURSE, 50)], 22, **corrects
			)
			self.assertEqual(threshold_row(self.company, 2026, raised)["place"], "IT")
			self.assertEqual(return_rows(self.company, 2026, "Q3"), [])
			self.assertEqual(
				return_rows(self.company, 2026, "Q3", "correction"), [("IT", "Correction of Q2.2026", 11)]
			)
			wrong = invoice(
				"d3", self.company, "2026-08-11", self.consumer, MALTA_18, [(COURSE, 50)], **corrects
			)
			self.assertIn(f"the invoice corrects {original}", self.stopped(wrong))

	def test_debit_note_needs_no_evidence_of_its_own(self):
		with rolled_back():
			original = union_invoice(
				"ev1", self.company, "2026-06-10", self.consumer, UNION, [(SERVICE, 10500, ELECTRONIC)], 19
			)
			corrects = {"is_debit_note": 1, "return_against": original}
			raised = union_invoice(
				"ev2",
				self.company,
				"2026-06-20",
				self.consumer,
				UNION,
				[(SERVICE, 50, ELECTRONIC)],
				19,
				**corrects,
			)
			self.assertIn("evidence: ", threshold_row(self.company, 2026, original)["check"])
			self.assertEqual(threshold_row(self.company, 2026, raised)["check"], "ok")

	def test_purchase_return_after_the_change_to_article_10(self):
		"""The self-charged VAT of a purchase under Article 12, returned in an Article 10 period, is no difference of the
		return and stays on its account."""
		with rolled_back():
			set_periods(
				self.assets,
				(registration.ARTICLE_11, "2023-01-01", "2026-02-28"),
				(registration.ARTICLE_12, "2023-01-01", "2026-02-28"),
				(registration.ARTICLE_10, "2026-03-01", None),
			)
			purchases.ensure_party("Supplier", purchases.SUPPLIER)
			purchases.purchase("corrections service", self.assets, "2026-02-01", EU_SERVICES_12, 200)
			original = frappe.db.get_value(
				"Purchase Invoice", {"remarks": "MC vat test corrections service", "docstatus": 1}
			)
			returned = make_return_doc("Purchase Invoice", original)
			returned.update({"set_posting_time": 1, "posting_date": "2026-10-06", "payment_schedule": []})
			returned.insert()
			returned.submit()
			moved = frappe.db.get_value(
				"GL Entry",
				{
					"voucher_no": returned.name,
					"account": declaration_books.payable_account(self.assets),
					"is_cancelled": 0,
				},
				"debit",
			)
			self.assertEqual(moved, 36)
			data = books.vat_return(self.assets, date(2026, 10, 1), date(2026, 12, 31))
			self.assertEqual([i.name for i in data.result.other_registration], [returned.name])
			self.assertEqual((data.differences, data.movements["output_reverse"]), ([], 0))

	def test_row_at_rate_0_of_a_credit_note(self):
		with rolled_back():
			original = submitted(
				"z1",
				self.company,
				"2026-03-01",
				self.consumer,
				MALTA_18,
				[(ZERO, 100, {"item_tax_template": ZERO_TEMPLATE}), (SERVICE, 100)],
				**{AS_INVOICED_FIELD: 1},
			)
			credit = note_of(original, "2026-04-01", submit=False, **{AS_INVOICED_FIELD: 0})
			self.assertEqual(credit.items[0].item_tax_template, ZERO_TEMPLATE)
			for number, messages in ((0, 0), (1, 1)):
				credit.items[number].item_tax_template = ZERO_TEMPLATE
				for link in (credit.items[number].sales_invoice_item, None):
					credit.items[number].sales_invoice_item = link
					self.assertEqual(len(sale.unrated_rows(credit)), messages, (number, link))
			credit.reload()
			credit.submit()

	def test_return_by_the_place_of_each_line(self):
		"""Sales to a consumer in Germany: goods dispatched to Cyprus, whose standard rate equals the German one, and a
		course held in Italy, each with a credit note."""
		with rolled_back():
			dispatched = {DISPATCHED_FIELD: 1, TRANSPORT_END_FIELD: "Cyprus"}
			items = [(GOODS_ITEM, 12000)]
			goods = union_invoice(
				"o1", self.company, "2026-04-10", self.consumer, UNION_GOODS, items, 19, **dispatched
			)
			course = union_invoice(
				"o2", self.company, "2026-04-11", self.consumer, UNION, [(COURSE, 100)], 22, **IN_ITALY
			)
			self.assertEqual(
				return_rows(self.company, 2026, "Q2"), [("IT", 22, 100, 22), ("CY", 19, 12000, 2280)]
			)
			self.assertNotIn("matches no rate", return_note(self.company, 2026, "Q2"))
			self.assertEqual(obligation_books.oss_amount(self.company, 2026, 2), 230200)
			note_of(course, "2026-05-10")
			self.assertEqual(return_rows(self.company, 2026, "Q2")[0], ("IT", 22, 0, 0))
			note_of(goods, "2026-07-10")
			self.assertEqual(
				return_rows(self.company, 2026, "Q3", "correction"), [("CY", "Correction of Q2.2026", -2280)]
			)

	def test_registration_on_the_date_of_the_corrected_sale(self):
		"""After the end of the registration the note of the return names a sale and leaves out a credit note of a sale
		before that end."""
		with rolled_back():
			set_periods(
				self.company,
				(registration.ARTICLE_10, "2025-01-01", None),
				(registration.UNION_SCHEME, "2025-01-01", "2026-06-30"),
			)
			items = [(COURSE, 100)]
			original = union_invoice(
				"q1", self.company, "2026-06-10", self.consumer, UNION, items, 22, **IN_ITALY
			)
			note_of(original, "2026-07-10")
			marked = {AS_INVOICED_FIELD: 1, **IN_ITALY}
			later = union_invoice("q2", self.company, "2026-07-11", self.consumer, UNION, items, 22, **marked)
			self.assertIn(
				f"Counted sales outside the registration under the Union scheme: {later}.",
				return_note(self.company, 2026, "Q3"),
			)

	def test_return_of_one_invoice_in_two_member_states(self):
		"""An invoice made in the form with lines in Italy and Germany and one VAT row at 22%: each Member State with
		the net amount and the VAT of its line, and a note on the rate of the line in Germany."""
		with rolled_back():
			items = [(COURSE, 100), (SERVICE, 200, {SERVICE_RULE_FIELD: LONG_HIRE})]
			name = union_invoice(
				"m1", self.company, "2026-05-10", self.consumer, UNION, items, 22, **IN_ITALY
			)
			self.assertEqual(
				return_rows(self.company, 2026, "Q2"), [("DE", 22, 200, 44), ("IT", 22, 100, 22)]
			)
			note = return_note(self.company, 2026, "Q2")
			self.assertIn(f"{name}: VAT 44.00 on 200.00 matches no rate of DE", note)
			self.assertIn("Union scheme; 1 counted.", note)
			note_of(name, "2026-05-20")
			self.assertEqual(return_rows(self.company, 2026, "Q2"), [("DE", 22, 0, 0), ("IT", 22, 0, 0)])
			rows = oss_books.item_rows([name])

			def shares() -> list[tuple]:
				found = oss_books.union_vat(self.company, {name: rows})
				return [found[row.name] for row in rows]

			self.assertEqual(shares(), [(2200, (22.0,)), (4400, (22.0,))])
			first = frappe.db.get_value(books.DETAIL_DOCTYPE, {"item_row": rows[0].name})
			frappe.db.delete(books.DETAIL_DOCTYPE, {"name": first})
			self.assertEqual([vat for vat, _rates in shares()], [0, 6600])
			frappe.db.delete(books.DETAIL_DOCTYPE, {"parent": name})
			self.assertEqual(shares(), [(2200, ()), (4400, ())])

	def test_vat_row_of_a_fixed_amount(self):
		"""The rate of a VAT row of the type Actual, which ERPNext computes from its amount, names no rate of the
		return; the rate follows from the net amount and the VAT."""
		with rolled_back():
			hire = [
				(SERVICE, 100, {SERVICE_RULE_FIELD: LONG_HIRE}),
				(SERVICE, 50, {SERVICE_RULE_FIELD: LONG_HIRE}),
			]
			doc = invoice("ac1", self.company, "2026-05-10", self.consumer, UNION, hire)
			doc.taxes[0].update({"charge_type": "Actual", "rate": 0, "tax_amount": 28.5})
			doc.save()
			doc.submit()
			found = oss_books.union_vat(self.company, {doc.name: oss_books.item_rows([doc.name])})
			self.assertEqual([found[row.name] for row in doc.items], [(1900, ()), (950, ())])
			self.assertEqual(return_rows(self.company, 2026, "Q2"), [("DE", 19, 150, 28.5)])

	def test_return_of_places_not_decided_and_outside_the_scheme(self):
		"""A chain of supplies follows the customer's country with a note, an invoice marked Tax as Invoiced its decided
		place; a supply in Malta or outside the EU, by a customer's country as well, is not counted."""
		marked = {AS_INVOICED_FIELD: 1}
		with rolled_back():
			union_invoice(
				"i0",
				self.company,
				"2026-05-01",
				self.consumer,
				UNION,
				[(COURSE, 10)],
				22,
				**IN_ITALY,
				**marked,
			)
			items = [(GOODS_ITEM, 100)]
			chain = union_invoice(
				"i1",
				self.company,
				"2026-05-02",
				self.consumer,
				UNION_GOODS,
				items,
				19,
				**{TRIANGULAR_FIELD: 1},
			)
			malta = union_invoice(
				"i2", self.company, "2026-05-03", self.consumer, UNION, [(SERVICE, 100)], 19, **marked
			)
			american = union_invoice(
				"i4",
				self.company,
				"2026-05-05",
				ensure_customer("business_us"),
				UNION_GOODS,
				items,
				19,
				**{TRIANGULAR_FIELD: 1},
			)
			swiss = {PLACE_COUNTRY_FIELD: "Switzerland", **marked}
			outside = union_invoice(
				"i3", self.company, "2026-05-04", self.consumer, UNION, [(COURSE, 100)], 19, **swiss
			)
			self.assertEqual(
				return_rows(self.company, 2026, "Q2"), [("IT", 22, 10, 2.2), ("DE", 19, 100, 19)]
			)
			note = return_note(self.company, 2026, "Q2")
			self.assertIn(f"{chain}: place of supply not decided (in a chain of supplies", note)
			self.assertIn("taken from the customer's country, DE.", note)
			self.assertIn(f"{malta}: a supply taking place in Malta is declared in the VAT return", note)
			for name in (outside, american):
				self.assertIn(f"{name}: a supply taking place outside the EU", note)

	def test_credit_note_of_a_place_not_decided(self):
		"""The credit note of a chain of supplies, made after a move of the customer to France, is declared under the
		country of the sale and checked against its category."""
		with rolled_back():
			chain = {TRIANGULAR_FIELD: 1}
			items = [(GOODS_ITEM, 100)]
			original = union_invoice(
				"y1", self.company, "2026-05-02", self.consumer, UNION_GOODS, items, 19, **chain
			)
			frappe.db.set_value("Address", sale.customer_address(self.consumer), "country", "France")
			credit = note_of(original, "2026-05-20").name
			self.assertEqual(stored_country(credit), "France")
			self.assertEqual(return_rows(self.company, 2026, "Q2"), [("DE", 19, 0, 0)])
			self.assertNotIn("does not fit", threshold_row(self.company, 2026, credit)["check"])
			frappe.db.set_value("Sales Invoice", credit, "tax_category", MALTA_18)
			check = threshold_row(self.company, 2026, credit)["check"]
			self.assertIn("place not decided: ", check)
			self.assertIn(f"expected {UNION_GOODS}, the category of {original}", check)

	def test_customer_changed_after_the_sale(self):
		"""A move of the customer to France and a VAT number entered later leave the place and the return of a booked
		sale unchanged; a sale after the change follows the present values."""
		with rolled_back():
			hire = [(SERVICE, 100, {SERVICE_RULE_FIELD: LONG_HIRE})]
			name = union_invoice("k1", self.company, "2026-05-10", self.consumer, UNION, hire, 19)
			self.assertEqual(stored_country(name), "Germany")
			frappe.db.set_value("Address", sale.customer_address(self.consumer), "country", "France")
			frappe.db.set_value("Customer", self.consumer, "tax_id", "DE999999996")
			self.assertEqual(return_rows(self.company, 2026, "Q2"), [("DE", 19, 100, 19)])
			row = threshold_row(self.company, 2026, name)
			self.assertEqual((row["country"], row["place"]), ("DE", "DE"))
			self.assertEqual((row["expected"], row["check"]), (UNION, "ok"))
			later = invoice("k2", self.company, "2026-05-11", self.consumer, BOX_1, hire)
			later.submit()
			self.assertEqual(later.get(STORED_COUNTRY_FIELD), "France")
			row = threshold_row(self.company, 2026, later.name)
			self.assertEqual((row["place"], row["check"]), ("FR", "ok"))

	def test_vat_number_missing_on_a_booked_sale(self):
		"""An invoice without a VAT number takes the present one of the Customer in a category of business customers
		in other Member States, and for a customer outside the EU."""
		with rolled_back():
			name = submitted("b1", self.company, "2026-05-10", self.business, BOX_1, [(SERVICE, 100)])
			frappe.db.set_value("Sales Invoice", name, "tax_id", None)
			self.assertEqual(threshold_row(self.company, 2026, name)["check"], "ok")
			frappe.db.set_value("Sales Invoice", name, "tax_category", MALTA_18)
			row = threshold_row(self.company, 2026, name)
			self.assertEqual((row["place"], row["check"]), ("Malta", "ok"))
			american = ensure_customer("business_us")
			name = submitted("b2", self.company, "2026-05-11", american, OUTSIDE, [(SERVICE, 100)])
			frappe.db.set_value("Sales Invoice", name, "tax_id", None)
			self.assertEqual(threshold_row(self.company, 2026, name)["check"], "ok")

	def test_country_of_the_customer_at_the_submission(self):
		"""An entered country applies to an invoice without a billing address and is removed beside one. On a submitted
		invoice it corrects the one of the submission, and the patch writes a country only when both are empty."""
		with rolled_back():
			doc = invoice("l1", self.company, "2026-05-10", self.consumer, MALTA_18, [(SERVICE, 100)])
			address = sale.customer_address(self.consumer)
			for own, entered, stored in ((address, None, "Germany"), (None, "Italy", "Italy")):
				doc.customer_address = own
				doc.set(CUSTOMER_COUNTRY_FIELD, "Italy")
				sale.store_customer_facts(doc)
				self.assertEqual(
					(doc.get(CUSTOMER_COUNTRY_FIELD), doc.get(STORED_COUNTRY_FIELD)), (entered, stored)
				)
			doc.reload()
			doc.submit()
			self.assertEqual(stored_country(doc.name), "Germany")
			frappe.db.set_value("Sales Invoice", doc.name, STORED_COUNTRY_FIELD, None)
			modified = frappe.db.get_value("Sales Invoice", doc.name, "modified")
			patch.execute()
			self.assertEqual(stored_country(doc.name), "Germany")
			self.assertEqual(oss_books.store_countries(), 0)
			self.assertEqual(frappe.db.get_value("Sales Invoice", doc.name, "modified"), modified)
			doc.reload()
			doc.set(CUSTOMER_COUNTRY_FIELD, "Italy")
			doc.save()
			self.assertEqual(threshold_row(self.company, 2026, doc.name)["country"], "IT")
			for stored in ("France", None):
				frappe.db.set_value("Sales Invoice", doc.name, STORED_COUNTRY_FIELD, stored)
				self.assertEqual(oss_books.store_countries(), 0)
				self.assertEqual(stored_country(doc.name), stored)
				self.assertEqual(threshold_row(self.company, 2026, doc.name)["country"], "IT")

	def test_item_marked_as_fixed_asset_after_its_sale(self):
		with rolled_back():
			for number in (1, 2):
				items = [(GOODS_ITEM, 20000)]
				submitted(f"f{number}", self.small, f"2025-0{number}-10", self.consumer, SALE_OF_GOODS, items)
			before = turnover(self.small, 2025)
			self.assertEqual(before[0], 40000)
			self.assertIn("exceeded on", before[1])
			frappe.db.set_value("Item", GOODS_ITEM, "is_fixed_asset", 1)
			self.assertEqual(turnover(self.small, 2025), before)
			facts = oss_books.item_facts([GOODS_ITEM, SERVICE])
			for mark, item, expected in (
				(0, GOODS_ITEM, False),
				(None, GOODS_ITEM, True),
				(1, SERVICE, True),
				(None, SERVICE, False),
			):
				found = oss_books.row_facts(frappe._dict(item_code=item, is_fixed_asset=mark), facts)
				self.assertEqual(found["fixed_asset"], expected, (mark, item))

	def test_item_changed_after_its_sale(self):
		"""A distance sale and a service keep their place, the return and the threshold after a change of the kind and
		the special goods of their Items, and the fields of the user stay empty; a row without stored facts follows the
		Item. A credit note made after the change has the facts of the sale."""
		with rolled_back():
			items = [(GOODS_ITEM, 12000)]
			goods = union_invoice(
				"w1",
				self.company,
				"2026-04-10",
				self.consumer,
				UNION_GOODS,
				items,
				19,
				**{DISPATCHED_FIELD: 1},
			)
			service = submitted("w2", self.company, "2026-04-11", self.consumer, MALTA_18, [(PLAIN, 300)])
			facts = (
				*(STORED_FACTS[f] for f in (SUPPLY_KIND_FIELD, SPECIAL_GOODS_FIELD)),
				SUPPLY_KIND_FIELD,
				SPECIAL_GOODS_FIELD,
			)

			def state() -> tuple:
				rows = [threshold_row(self.company, 2026, name) for name in (goods, service)]
				return (
					return_rows(self.company, 2026, "Q2"),
					[(row["line"], row["place"], row["total"], row["check"]) for row in rows],
				)

			before = state()
			self.assertEqual(before[0], [("DE", 19, 12000, 2280)])
			self.assertEqual([row[1] for row in before[1]], ["DE", "Malta"])
			frappe.db.set_value("Item", GOODS_ITEM, SPECIAL_GOODS_FIELD, MARGIN)
			frappe.db.set_value("Item", PLAIN, SUPPLY_KIND_FIELD, TBE)
			self.assertEqual(state(), before)
			for name, kind in ((goods, GOODS), (service, SERVICES)):
				(row,) = frappe.get_all("Sales Invoice Item", {"parent": name}, [*facts], as_list=True)
				self.assertEqual([value or "" for value in row], [kind, "", "", ""])
			credit = note_of(goods, "2026-04-20")
			row = credit.items[0]
			self.assertEqual([row.get(f) or "" for f in facts], [GOODS, "", "", ""])
			self.assertEqual(return_rows(self.company, 2026, "Q2"), [("DE", 19, 0, 0)])
			without_stored_facts(goods)
			self.assertEqual(threshold_row(self.company, 2026, goods)["place"], "Malta")
			self.assertEqual(return_rows(self.company, 2026, "Q2"), [])

	def test_row_of_a_credit_note_without_a_link(self):
		"""A row without a kind and without a link to the row it corrects has the kind of the corrected invoice."""
		with rolled_back():
			items = [(PLAIN, 100, ELECTRONIC)]
			original = submitted("j1", self.company, "2026-05-10", self.consumer, MALTA_18, items)
			credit = note_of(original, "2026-05-20", submit=False)
			credit.items[0].update({"sales_invoice_item": None, SUPPLY_KIND_FIELD: None})
			sale.store_item_facts(credit)
			self.assertEqual(credit.items[0].get(STORED_FACTS[SUPPLY_KIND_FIELD]), TBE)

	def test_kind_of_a_row_by_its_own_mark(self):
		"""A sold fixed asset stays goods in the recapitulative statement and in the place of supply after the mark of
		its Item is removed, on a row without stored facts as well. Its credit note made afterwards has the kind and the
		customer's VAT number of the sale."""

		def stated(name: str, first: date) -> tuple:
			found = recap_books.invoice_supplies(self.company, first, date(2026, 6, 30))
			lines = oss_books.seller(self.company, 2026)[0].lines
			return (
				[(s.vat_number, s.goods, s.services) for s in found if s.name == name],
				[line.kind for line in lines if line.invoice == name],
			)

		with rolled_back():
			items = [(ASSET_ITEM, 300, {"asset": ensure_asset("corrections recap", self.company)})]
			name = submitted(
				"r1", self.company, "2026-05-10", self.business, BOX_1, items, **{DISPATCHED_FIELD: 1}
			)
			number = frappe.db.get_value("Sales Invoice", name, "tax_id")
			frappe.db.set_value("Item", ASSET_ITEM, "is_fixed_asset", 0)
			for _facts in ("stored", "not stored"):
				self.assertEqual(stated(name, date(2026, 5, 1)), ([(number, 30000, 0)], [GOODS]))
				without_stored_facts(name)
			frappe.db.set_value("Customer", self.business, "tax_id", "DE999999996")
			credit = note_of(name, "2026-06-10")
			row = credit.items[0]
			self.assertEqual((credit.tax_id, row.is_fixed_asset), ("DE999999996", 0))
			self.assertEqual(row.get(STORED_FACTS[SUPPLY_KIND_FIELD]), GOODS)
			for _facts in ("stored", "not stored"):
				for first in (date(2026, 5, 1), date(2026, 6, 1)):
					self.assertEqual(stated(credit.name, first), ([(number, -30000, 0)], [GOODS]))
				without_stored_facts(credit.name)

	def test_goods_beside_a_capital_asset(self):
		"""Goods of 5,000 on an invoice of the sale of a capital asset count towards the turnover, a credit note over
		them alone reduces it, also one of the next year, and an invoice of that category without a fixed asset counts
		0."""
		with rolled_back():
			held = {"asset": ensure_asset("corrections beside", self.small, first_used="2025-01-15")}
			start = turnover(self.small, 2025)[0]
			items = [(ASSET_ITEM, 300, held), (GOODS_ITEM, 5000)]
			name = submitted("g1", self.small, "2025-05-10", self.consumer, CAPITAL_ASSET, items)
			submitted("g2", self.small, "2025-05-11", self.consumer, CAPITAL_ASSET, [(GOODS_ITEM, 700)])
			self.assertEqual(turnover(self.small, 2025)[0], start + 5000)
			_columns, rows, _note = vat_declaration_article_11_malta.execute(
				{"company": self.small, "year": 2025, "show_invoices": 1}
			)
			row = next(row for row in rows if row.get("voucher_no") == name)
			self.assertEqual((row["amount"], row["capital_assets"], row["turnover"]), (5300, 300, 5000))
			keys = [row.get("key") for row in rows]
			in_box_1 = rows[keys.index("box_1") + 1 : keys.index("box_2")]
			self.assertIn(name, [row["voucher_no"] for row in in_box_1])
			goods = make_return_doc("Sales Invoice", name).items[1:]
			credit = note_of(name, "2025-06-10", items=goods)
			self.assertEqual(turnover(self.small, 2025)[0], start)
			credit.items[0].db_set("sales_invoice_item", None)
			credit.items[0].db_set("is_fixed_asset", 1)
			self.assertEqual(turnover(self.small, 2025)[0], start)
			held = {"asset": ensure_asset("corrections sold", self.small, first_used="2025-01-15")}
			items = [(ASSET_ITEM, 300, held), (GOODS_ITEM, 100)]
			name = submitted("g3", self.small, "2025-06-11", self.consumer, SALE_OF_GOODS, items)
			found = sold(self.small, 2025, name)
			self.assertEqual((found.capital_assets, found.beside_malta), (30000, 0))
			self.assertEqual(turnover(self.small, 2025)[0], start + 100)
			credit.reload()
			credit.cancel()
			goods = make_return_doc("Sales Invoice", credit.return_against).items[1:]
			later = note_of(credit.return_against, "2026-02-10", items=goods)
			self.assertEqual(sold(self.small, 2026, later.name).beside_malta, -500000)

	def test_supplies_outside_malta_beside_a_capital_asset(self):
		"""The other lines of a sale of a capital asset count by their own place: outside Malta in 2024 and not in 2025,
		a place not decided as a supply in Malta."""
		for year, counted in ((2024, 105000), (2025, 0)):
			with self.subTest(year=year), rolled_back():
				held = {"asset": ensure_asset(f"corrections {year}", self.assets, first_used="2023-01-15")}
				items = [(ASSET_ITEM, 300, held), (COURSE, 1000), (GOODS_ITEM, 50)]
				marked = {AS_INVOICED_FIELD: 1}
				name = submitted(
					"p1",
					self.assets,
					f"{year}-05-10",
					self.consumer,
					CAPITAL_ASSET,
					items,
					**IN_ITALY,
					**marked,
				)
				found = sold(self.assets, year, name)
				self.assertEqual(
					(found.capital_assets, found.beside_malta, found.beside_outside), (30000, 0, 105000)
				)
				version = rules.small_enterprise(date(year, 12, 31))
				self.assertEqual(declaration.turnover_amount(found, version), counted)
				held = {
					"asset": ensure_asset(f"corrections chain {year}", self.assets, first_used="2023-01-15")
				}
				items = [(ASSET_ITEM, 300, held), (GOODS_ITEM, 60)]
				marked[TRIANGULAR_FIELD] = 1
				name = submitted(
					"p2", self.assets, f"{year}-05-11", self.consumer, CAPITAL_ASSET, items, **marked
				)
				found = sold(self.assets, year, name)
				self.assertEqual((found.beside_malta, found.beside_outside), (6000, 0))

	def test_no_recorded_rate_of_the_union_scheme(self):
		"""Without a rate of the Member State the answer lists it with the date and writes no invoice of the line, and
		the submission is stopped; a credit note of an invoice booked before passes."""
		with rolled_back():
			items = [(COURSE, 100)]
			doc = invoice("x1", self.company, "2026-05-10", self.consumer, UNION, items, **IN_ITALY)
			original = union_invoice(
				"x2", self.company, "2026-05-09", self.consumer, UNION, items, 22, **IN_ITALY
			)
			frappe.db.delete(oss_books.RATE_DOCTYPE, {"member_state": "IT"})
			lines = [{"item_code": COURSE, "amount": 122}, {"item_code": SERVICE, "amount": 118}]
			facts = {"place_country": "IT"}
			for gross, nets in ((0, (122, 118)), (1, (103.39, 100))):
				answer = sale.treatment(
					self.company, "2026-05-10", self.consumer, lines, facts=facts, amounts_include_vat=gross
				)
				(entry,) = answer["missing"]
				self.assertEqual((entry["line"], entry["field"]), (0, "union scheme rate"))
				self.assertEqual((entry["member_state"], entry["date"]), ("IT", "2026-05-10"))
				self.assertIn("Malta OSS VAT Rate has no rate of IT on 2026-05-10", entry["message"])
				self.assertIn("Fourteenth Schedule, Part Seven", entry["provision"])
				first, second = answer["lines"]
				self.assertEqual(first["place"]["where"], "IT")
				self.assertEqual((first["tax_category"], first["invoice"]), (None, None))
				self.assertEqual((second["tax_category"], second["invoice"]), (MALTA_18, 0))
				self.assertEqual((first["net"], second["net"]), nets)
				self.assertEqual([found["lines"] for found in answer["invoices"]], [[1]])
			message = self.stopped(doc)
			self.assertIn("Rows 1 (Services): Malta OSS VAT Rate has no rate of IT on 2026-05-10", message)
			self.assertNotIn("does not fit", message)
			note_of(original, "2026-05-11")

	def test_recorded_rate_on_the_date_of_the_corrected_sale(self):
		"""The rate of Germany ends on 2026-05-31: a sale after that day is stopped, the credit note of an earlier sale
		without a tax category passes."""
		with rolled_back():
			current = {"member_state": "DE", "valid_to": ["is", "not set"]}
			frappe.db.set_value(oss_books.RATE_DOCTYPE, current, "valid_to", "2026-05-31")
			hire = [(SERVICE, 100, {SERVICE_RULE_FIELD: LONG_HIRE})]
			original = union_invoice("rd1", self.company, "2026-05-10", self.consumer, UNION, hire, 19)
			frappe.db.set_value("Sales Invoice", original, "tax_category", None)
			later = invoice("rd2", self.company, "2026-06-10", self.consumer, UNION, hire)
			self.assertIn("Malta OSS VAT Rate has no rate of DE on 2026-06-10", self.stopped(later))
			note_of(original, "2026-06-10", tax_category=UNION)

	def test_business_customers_outside_the_union_scheme(self):
		"""A hotel service in Italy, and goods dispatched to Germany after the threshold is exceeded: the Union scheme
		applies to a consumer, not to a customer with a VAT number of Germany or of Malta."""
		hotel = {"item_code": SERVICE, "amount": 100, "service_rule": IMMOVABLE}
		goods = {"item_code": GOODS_ITEM, "amount": 100}
		with rolled_back():
			items = [(GOODS_ITEM, 12000)]
			union_invoice(
				"h1",
				self.company,
				"2026-03-20",
				self.consumer,
				UNION_GOODS,
				items,
				19,
				**{DISPATCHED_FIELD: 1},
			)
			for line, facts, number, business, consumer in (
				(hotel, {"place_country": "IT"}, "DE123456788", OUTSIDE, UNION),
				(goods, {"dispatched": 1}, "MT12345674", MALTA_18, UNION_GOODS),
			):
				for tax_id, expected in ((number, business), ("", consumer)):
					answer = sale.treatment(
						self.company, "2026-04-01", {"country": "DE", "tax_id": tax_id}, [line], facts=facts
					)
					self.assertEqual(answer["lines"][0]["tax_category"], expected, (line, tax_id))

	def test_unknown_names_are_refused(self):
		row = {"item_code": SERVICE, "amount": 100}
		consumer = {"country": "US"}
		for customer, line, facts, named in (
			(consumer, row, {"dispached": 1}, "facts: dispached is none of"),
			(consumer, {**row, "servicerule": "x", "vat": 5}, {}, "Line 1: servicerule, vat is none of"),
			({"country": "US", "busines": 1}, row, {}, "customer: busines is none of"),
		):
			with self.assertRaises(frappe.ValidationError) as caught:
				sale.treatment(self.company, "2026-04-01", customer, [line], facts=facts)
			self.assertIn(named, str(caught.exception))
		names = ("service_rule", "special_goods", "exemption", "exemption_item")
		answer = sale.treatment(
			self.company,
			"2026-04-01",
			{"name": "", "country": "US", "business": 0, "tax_id": "", "proof": 0},
			[{**row, "kind": SERVICES, "rate": 18, **dict.fromkeys(names, "")}],
			facts=dict.fromkeys(sale.SALE_FACTS, ""),
		)
		self.assertEqual(answer["lines"][0]["tax_category"], MALTA_18)
