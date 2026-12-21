"""Integration tests of the rows of a credit note without a link to the row they correct (docs/place-of-supply.md,
"Rows of a credit note or debit note"): the row found in the corrected invoice, the stop of the submission for a row not
identified in the Union scheme, and its declaration in the reports.

The companies, Items and customers are those of test_sale_books. Every record and change is rolled back at the end of
its test. All figures and names are invented.
Run: bench --site <test site> run-tests --module malta_compliance.tests.test_corrected_rows
"""

import unittest
from datetime import date

import frappe

from malta_compliance.setup.vat import (
	AS_INVOICED_FIELD,
	CUSTOMER_COUNTRY_FIELD,
	DISPATCHED_FIELD,
	EXEMPTION_FIELD,
	EXEMPTION_ITEM_FIELD,
	SERVICE_RULE_FIELD,
	STORED_FACTS,
	SUPPLY_KIND_FIELD,
	TRIANGULAR_FIELD,
)
from malta_compliance.tests import test_sale_books as base
from malta_compliance.tests.test_corrections import (
	IN_ITALY,
	note_of,
	return_note,
	return_rows,
	threshold_row,
	union_invoice,
)
from malta_compliance.tests.test_sale_books import (
	BOX_1,
	COURSE,
	GOODS_ITEM,
	MALTA_18,
	PLAIN,
	SERVICE,
	UNION,
	ZERO,
	ZERO_TEMPLATE,
	ensure_customer,
	limited_user,
	rolled_back,
	submitted,
)
from malta_compliance.vat import oss, oss_books, recap_books
from malta_compliance.vat.oss_rules import ACTIVITY, GOODS, LONG_HIRE, SERVICES, TBE, WITHOUT_CREDIT

HIRE = {SERVICE_RULE_FIELD: LONG_HIRE}
EXEMPT_HIRE = {**HIRE, EXEMPTION_FIELD: WITHOUT_CREDIT, EXEMPTION_ITEM_FIELD: "item 9"}
EVENT = {SERVICE_RULE_FIELD: ACTIVITY}
ENTERED = ("sales_invoice_item", *STORED_FACTS)
AS_INVOICED = {AS_INVOICED_FIELD: 1}
# An event of 100 in Italy and a hire of 200 to the customer in Germany, by two Items and by one.
TWO_ITEMS = [(COURSE, 100), (SERVICE, 200, HIRE)]
ONE_ITEM = [(SERVICE, 100, EVENT), (SERVICE, 200, HIRE)]


class TestCorrectedRows(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		base.TestSaleBooks.setUpClass.__func__(cls)

	def setUp(self):
		frappe.set_user("Administrator")

	def original(self, items: list, rate: float = 22, category: str = UNION, **facts) -> str:
		"""The name of a submitted invoice of 2026-05-10 for a place in Italy."""
		return union_invoice(
			"cr", self.company, "2026-05-10", self.consumer, category, items, rate, **{**IN_ITALY, **facts}
		)

	def credit(self, original: str, rows: list, **values):
		"""A draft credit note of 2026-05-20 with rows (number of the row of the original or an Item, facts entered),
		without the links to the original and without its mark Tax as Invoiced."""
		doc = note_of(original, "2026-05-20", submit=False, **{AS_INVOICED_FIELD: 0, **values})
		made = list(doc.items)
		doc.items = []
		for source, facts in rows:
			item = {} if isinstance(source, int) else {"item_code": source, "item_name": source}
			row = frappe.copy_doc(made[source if isinstance(source, int) else 0])
			row.update({**dict.fromkeys(ENTERED), **item, **facts, "is_fixed_asset": 0, "idx": None})
			doc.append("items", row)
		doc.save()
		return doc

	def stopped(self, doc) -> str:
		"""The message of the stopped submission."""
		frappe.db.savepoint("mc_stopped")
		with self.assertRaises(frappe.ValidationError) as caught:
			doc.submit()
		frappe.db.rollback(save_point="mc_stopped")
		return str(caught.exception)

	def states(self, *names: str) -> list[tuple]:
		"""(Member State, net, reason of a place not decided) of the invoices in the return of the second quarter."""
		sales = oss_books.union_sales(self.company, date(2026, 4, 1), date(2026, 6, 30))
		return [(s.state, s.net, s.undecided) for s in sales if s.name in names]

	def lines(self, name: str) -> list:
		"""The lines of an invoice of 2026 as the reports read them."""
		return [line for line in oss_books.seller(self.company, 2026)[0].lines if line.invoice == name]

	def test_item_with_one_set_of_facts(self):
		"""The row has the facts of the row of its Item, the second one of the invoice, after a change of the Item as
		well; its kind entered beside an Item of the invoice does not count."""
		with rolled_back():
			name = self.original(TWO_ITEMS)
			frappe.db.set_value("Item", SERVICE, SERVICE_RULE_FIELD, ACTIVITY)
			for facts in ({}, {SUPPLY_KIND_FIELD: GOODS}):
				doc = self.credit(name, [(1, facts)])
				doc.submit()
				self.assertEqual(self.states(doc.name), [("DE", -20000, "")])
				row = doc.items[0]
				stored = [row.get(field) or "" for field in STORED_FACTS.values()]
				self.assertEqual(stored, [SERVICES, LONG_HIRE, "", "", ""])
				found = threshold_row(self.company, 2026, doc.name)
				self.assertEqual((found["place"], found["check"]), ("DE", "ok"))
				doc.cancel()

	def test_item_with_two_sets_of_facts(self):
		"""A row of an Item sold in Italy and in Germany is stopped; the facts entered on it name the row, and a kind
		common to both rows does not."""
		with rolled_back():
			name = self.original(ONE_ITEM)
			for facts in ({}, {SUPPLY_KIND_FIELD: SERVICES}):
				message = self.stopped(self.credit(name, [(1, facts)]))
				self.assertIn(
					f"Rows 1 ({SERVICES}): the row of {name} corrected by this credit note", message
				)
				self.assertIn("take place in more than one state: DE, IT.", message)
				self.assertIn(
					f"create the credit note from {name} with Create > Return / Credit Note", message
				)
				self.assertIn("enter Malta Supply Kind and the facts of the corrected row", message)
				self.assertNotIn("does not fit", message)
			for facts, state in ((HIRE, "DE"), (EVENT, "IT"), ({**HIRE, SUPPLY_KIND_FIELD: SERVICES}, "DE")):
				doc = self.credit(name, [(1, facts)])
				doc.submit()
				self.assertEqual(self.states(doc.name), [(state, -20000, "")])
				doc.cancel()
			linked = note_of(name, "2026-05-20")
			self.assertEqual(sorted(self.states(linked.name)), [("DE", -20000, ""), ("IT", -10000, "")])

	def test_kind_of_another_item(self):
		"""A row of an Item sold in Italy and in Germany is stopped as well when the kind entered on it is the one of a
		row of another Item in Malta."""
		with rolled_back():
			name = self.original([*ONE_ITEM, (PLAIN, 50)], **AS_INVOICED)
			message = self.stopped(self.credit(name, [(1, {SUPPLY_KIND_FIELD: SERVICES})]))
			self.assertIn("take place in more than one state: DE, IT.", message)
			doc = self.credit(name, [(1, {SUPPLY_KIND_FIELD: SERVICES, **HIRE})])
			doc.submit()
			self.assertEqual(self.states(doc.name), [("DE", -20000, "")])

	def test_item_twice_in_one_state(self):
		"""A row of an Item sold twice in Germany passes beside another Item in Italy, without the fact of one row only."""
		with rolled_back():
			name = self.original([*TWO_ITEMS, (SERVICE, 50, EXEMPT_HIRE)])
			doc = self.credit(name, [(1, {})])
			doc.submit()
			self.assertEqual(self.states(doc.name), [("DE", -20000, "")])
			stored = [doc.items[0].get(field) or "" for field in STORED_FACTS.values()]
			self.assertEqual(stored, [SERVICES, LONG_HIRE, "", "", ""])

	def test_general_rule_beside_a_rule_of_its_own(self):
		"""The kind entered without a rule names the row of the general rule, before the rows of the kind with one. A
		link names it without an entered fact, and an entered rule the row of the Item before that of another Item."""
		with rolled_back():
			items = [(PLAIN, 50, EXEMPT_HIRE), (SERVICE, 200, HIRE), (SERVICE, 100)]
			business = ensure_customer("business")
			original = submitted("cr2", self.company, "2026-05-10", business, BOX_1, items, **AS_INVOICED)
			doc = self.credit(original, [(2, {SUPPLY_KIND_FIELD: SERVICES})], **AS_INVOICED)
			doc.submit()
			self.assertFalse(doc.items[0].get(STORED_FACTS[SERVICE_RULE_FIELD]))
			general, hire = (SERVICES, "", "", "", "", ()), (SERVICES, LONG_HIRE, "", "", "", ())
			(line,) = self.lines(doc.name)
			self.assertEqual(line.corrects, (general,))
			doc.cancel()
			linked = note_of(original, "2026-05-20")
			found = [(line.net, line.corrects) for line in self.lines(linked.name)]
			self.assertEqual(sorted(found)[:2], [(-20000, (hire,)), (-10000, (general,))])
			linked.cancel()
			doc = self.credit(original, [(1, HIRE)], **AS_INVOICED)
			doc.submit()
			(line,) = self.lines(doc.name)
			self.assertEqual(line.corrects, (hire,))

	def test_item_not_in_the_original(self):
		"""A row of another Item is stopped when the rows of the invoice take place in different states, passes with the
		facts of one of them, and follows an invoice in one state."""
		with rolled_back():
			name = self.original(TWO_ITEMS)
			self.assertIn("more than one state: DE, IT.", self.stopped(self.credit(name, [(PLAIN, {})])))
			doc = self.credit(name, [(PLAIN, HIRE)])
			doc.submit()
			self.assertEqual(self.states(doc.name), [("DE", -10000, "")])
			doc.cancel()
			frappe.get_doc("Sales Invoice", name).cancel()
			name = self.original([(COURSE, 100), (SERVICE, 200, EVENT)])
			doc = self.credit(name, [(PLAIN, {SUPPLY_KIND_FIELD: TBE})])
			doc.submit()
			self.assertEqual(self.states(doc.name), [("IT", -10000, "")])
			self.assertEqual(doc.items[0].get(STORED_FACTS[SERVICE_RULE_FIELD]), ACTIVITY)

	def test_row_not_identified_on_a_submitted_invoice(self):
		"""With the mark Tax as Invoiced the credit note passes. It is declared under the country of the customer
		of the corrected invoice, which is not the state of the first row, with a note, and the report of the threshold shows no place."""
		with rolled_back():
			name = self.original(ONE_ITEM)
			doc = self.credit(name, [(1, {})], **AS_INVOICED)
			doc.submit()
			frappe.db.set_value("Sales Invoice", doc.name, CUSTOMER_COUNTRY_FIELD, "France")
			event = self.credit(name, [(0, EVENT)])
			event.submit()
			reason = f"the corrected row of {name} is not identified; places of supply of the possible rows: DE, IT"
			self.assertEqual(self.states(doc.name), [("DE", -20000, reason)])
			self.assertEqual(self.states(event.name), [("IT", -10000, "")])
			self.assertEqual(return_rows(self.company, 2026, "Q2"), [("DE", 22, 0, 0), ("IT", 22, 0, 0)])
			self.assertIn(
				f"{doc.name}: place of supply not decided ({reason}); taken from the customer's country, DE.",
				return_note(self.company, 2026, "Q2"),
			)
			for facts in ("stored", "not stored"):
				row = threshold_row(self.company, 2026, doc.name)
				self.assertEqual((row["place"], row["expected"], row["amount"]), ("", UNION, -200), facts)
				self.assertEqual(row["check"], f"place not decided: {reason}")
				frappe.db.set_value("Sales Invoice", doc.name, AS_INVOICED_FIELD, 0)
				frappe.db.set_value(
					"Sales Invoice Item", {"parent": doc.name}, dict.fromkeys(STORED_FACTS.values())
				)

	def test_name_of_the_original_by_read_permission(self):
		"""The report names an invoice corrected by a readable credit note only to a user able to read it."""
		with rolled_back():
			chain = self.original(
				[(GOODS_ITEM, 100)],
				19,
				"VAT Box 2 Goods distance sales Union scheme",
				**{TRIANGULAR_FIELD: 1},
			)
			several = union_invoice(
				"cr3", self.company, "2026-05-10", self.consumer, UNION, ONE_ITEM, 22, **IN_ITALY
			)
			notes = [
				note_of(chain, "2026-05-20").name,
				self.credit(several, [(1, {})], **AS_INVOICED),
			]
			notes[1].submit()
			notes[1] = notes[1].name
			reader = ensure_customer("consumer_it")
			for note in notes:
				frappe.db.set_value("Sales Invoice", note, "customer", reader)
			frappe.set_user(limited_user(self.company, reader, "mc.corrections.limited@example.com"))
			for note, original in zip(notes, (chain, several), strict=True):
				check = threshold_row(self.company, 2026, note)["check"]
				self.assertIn("place not decided: ", check)
				self.assertIn("the invoice it corrects", check)
				self.assertNotIn(original, check)

	def test_row_not_identified_outside_the_union_scheme(self):
		"""In another category the credit note passes and has the place of the first row of the invoice."""
		with rolled_back():
			name = submitted(
				"cr4",
				self.company,
				"2026-05-10",
				self.consumer,
				MALTA_18,
				ONE_ITEM,
				**IN_ITALY,
				**AS_INVOICED,
			)
			doc = self.credit(name, [(1, {})])
			doc.submit()
			row = threshold_row(self.company, 2026, doc.name)
			self.assertEqual((row["place"], row["expected"], row["check"]), ("IT", MALTA_18, "ok"))

	def test_goods_and_services_in_one_state(self):
		"""A row of an invoice of goods and services in Germany passes; the return enters it under the one of its own kind
		with a note."""
		with rolled_back():
			union_invoice(
				"cr5",
				self.company,
				"2026-01-05",
				self.consumer,
				"VAT Box 2 Goods distance sales Union scheme",
				[(GOODS_ITEM, 12000)],
				19,
				**{DISPATCHED_FIELD: 1},
			)
			name = self.original(
				[(GOODS_ITEM, 100), (SERVICE, 50, HIRE)],
				19,
				**{DISPATCHED_FIELD: 1},
				**AS_INVOICED,
				mc_place_country="Malta",
			)
			doc = self.credit(name, [(PLAIN, {})])
			doc.submit()
			sales = oss_books.union_sales(self.company, date(2026, 4, 1), date(2026, 6, 30))
			(found,) = [s for s in sales if s.name == doc.name]
			self.assertEqual((found.part, found.state, found.undecided), (oss.SERVICES, "DE", ""))
			self.assertIn(
				f"{doc.name}: the corrected row of {name} is not identified; the possible rows are goods and "
				"services, entered under services.",
				return_note(self.company, 2026, "Q2"),
			)

	def test_debit_note_of_a_credit_note(self):
		"""A row without a link follows the credit note of the credit note's invoice up to that invoice."""
		with rolled_back():
			name = self.original(TWO_ITEMS)
			credit = note_of(name, "2026-05-20")
			credit.reload()
			raised = frappe.copy_doc(credit)
			raised.update(
				{
					"docstatus": 0,
					"is_return": 0,
					"is_debit_note": 1,
					"return_against": credit.name,
					"payment_schedule": [],
				}
			)
			raised.items = raised.items[1:]
			for row in raised.items:
				row.update({"docstatus": 0, "qty": 1, "rate": 40, "sales_invoice_item": None})
			for row in raised.taxes:
				row.docstatus = 0
			raised.insert()
			frappe.db.set_value("Item", SERVICE, SERVICE_RULE_FIELD, ACTIVITY)
			raised.submit()
			self.assertEqual(self.states(raised.name), [("DE", 4000, "")])
			against, rows = oss_books.corrections([raised])
			self.assertEqual(against, {raised.name: credit.name, credit.name: name})
			self.assertEqual({row.parent for row in rows}, {credit.name, name})

	def test_kind_in_the_recapitulative_statement_and_mark_of_a_fixed_asset(self):
		"""A row without a link has the kind of the row of its Item in the statement after the Item became a service."""
		with rolled_back():
			items = [(GOODS_ITEM, 100), (SERVICE, 200)]
			business = ensure_customer("business")
			name = submitted(
				"cr6", self.company, "2026-05-10", business, BOX_1, items, **{DISPATCHED_FIELD: 1}
			)
			frappe.db.set_value("Item", GOODS_ITEM, SUPPLY_KIND_FIELD, SERVICES)
			doc = self.credit(name, [(0, {})])
			doc.submit()
			for first in (date(2026, 5, 1), date(2026, 5, 15)):
				supplies = recap_books.invoice_supplies(self.company, first, date(2026, 6, 30))
				found = [(s.goods, s.services) for s in supplies if s.name == doc.name]
				self.assertEqual(found, [(-10000, 0)])

	def test_row_without_an_exemption(self):
		"""A row with the Item Tax Template of 0% passes when a row it may correct has the template, and is stopped when
		none has it."""
		with rolled_back():
			items = [(ZERO, 100, {"item_tax_template": ZERO_TEMPLATE}), (SERVICE, 200)]
			name = submitted("cr7", self.company, "2026-05-10", self.consumer, MALTA_18, items, **AS_INVOICED)
			zero = {"item_tax_template": ZERO_TEMPLATE}
			for source in (0, PLAIN):
				doc = self.credit(name, [(source, zero)])
				doc.submit()
				doc.cancel()
			message = self.stopped(self.credit(name, [(1, zero)]))
			self.assertIn(f"Row 1: the Item Tax Template {ZERO_TEMPLATE} without an exemption", message)

	def test_answer_for_the_booking_scripts(self):
		"""place_of_supply refuses an invoice of the Union scheme whose lines of the kind take place in two states, as
		the original of a credit note and as the booked invoice; one with lines of the kind in one state is answered."""
		with rolled_back():
			name = self.original([*TWO_ITEMS, (PLAIN, 50, {SUPPLY_KIND_FIELD: TBE})], **AS_INVOICED)
			for source in ({"against": name}, {"invoice": name}):
				with self.assertRaises(frappe.ValidationError) as caught:
					oss_books.place_of_supply(self.company, "2026-05-10", SERVICES, "DE", net=-100, **source)
				self.assertIn(
					f"The lines of {name} of the kind {SERVICES} take place in more than one state: DE, IT.",
					str(caught.exception),
				)
				answer = oss_books.place_of_supply(self.company, "2026-05-10", TBE, "DE", net=-100, **source)
				self.assertEqual(answer["where"], "MT")
			with self.assertRaises(frappe.ValidationError) as caught:
				oss_books.place_of_supply(self.company, "2026-05-10", GOODS, "DE", net=-100, against=name)
			self.assertIn(
				f"{name} has no line of the kind {GOODS}, and its lines take place in more than one state: DE, IT, Malta.",
				str(caught.exception),
			)
			frappe.db.set_value("Sales Invoice", name, "tax_category", MALTA_18)
			for source in ({"against": name}, {"invoice": name}):
				answer = oss_books.place_of_supply(
					self.company, "2026-05-10", SERVICES, "DE", net=-100, **source
				)
				self.assertEqual(answer["where"], "IT")
