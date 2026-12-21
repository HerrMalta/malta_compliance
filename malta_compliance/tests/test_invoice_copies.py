"""Integration tests of an amended and a duplicated Sales Invoice after a change of its Item, its customer or its
evidence (docs/place-of-supply.md, "Facts of a sale and their fields"): the copy follows the present values and the
entered ones, never those written by the submission of the first invoice.

The companies, Items and customers are those of test_sale_books. Every record and change is rolled back at the end of
its test. All figures and names are invented.
Run: bench --site <test site> run-tests --module malta_compliance.tests.test_invoice_copies
"""

import unittest

import frappe
from frappe.model import table_fields

from malta_compliance.malta_compliance.report.place_of_supply_threshold_malta import (
	place_of_supply_threshold_malta,
)
from malta_compliance.setup.vat import (
	CUSTOMER_COUNTRY_FIELD,
	DISPATCHED_FIELD,
	EVIDENCE_FIELD,
	EXEMPTION_FIELD,
	EXEMPTION_ITEM_FIELD,
	ITEM_FACTS,
	PROOF_FIELD,
	SERVICE_RULE_FIELD,
	STORED_COUNTRY_FIELD,
	STORED_FACTS,
	STORED_PROOF_FIELD,
	SUPPLY_KIND_FIELD,
)
from malta_compliance.tests import test_sale_books as base
from malta_compliance.tests.test_sale_books import (
	BOX_21,
	GOODS_ITEM,
	MALTA_18,
	PLAIN,
	SERVICE,
	TAX_FIELDS,
	UNION,
	ensure_customer,
	invoice,
	rolled_back,
	submitted,
)
from malta_compliance.vat import sale
from malta_compliance.vat.oss_rules import LONG_HIRE, SERVICES, TBE, WITHOUT_CREDIT

OUTSIDE = "VAT Box 2 Supply outside Malta"
UNION_GOODS = "VAT Box 2 Goods distance sales Union scheme"
HIRE = {SERVICE_RULE_FIELD: LONG_HIRE}
DATE = "2026-05-10"
# The ways to copy an invoice: the buttons of the form, the API and Auto Repeat.
AMEND, DUPLICATE = "amend", "duplicate"
AMEND_BY_API, DUPLICATE_BY_API, AUTO_REPEAT = "amend by API", "duplicate by API", "auto repeat"
AMENDMENTS = (AMEND, AMEND_BY_API)
DUPLICATES = (DUPLICATE, DUPLICATE_BY_API, AUTO_REPEAT)
# Fields left out by frappe.model.copy_doc of the form, beside the no_copy fields of a duplicate.
NOT_COPIED = ("name", "amended_from", "amendment_date", "cancel_reason")


def form_copy(doc, amend: bool):
	"""The copy of the form (frappe.model.copy_doc in create_new.js): a new document with the defaults and every field
	of the source, for a duplicate without the no_copy fields and tables. No value is fetched again."""

	def fill(target, source) -> None:
		for field in source.meta.fields:
			if field.fieldname in NOT_COPIED or (field.no_copy and not amend):
				continue
			if field.fieldtype not in table_fields:
				target.set(field.fieldname, source.get(field.fieldname))
				continue
			target.set(field.fieldname, [])
			for row in source.get(field.fieldname):
				fill(target.append(field.fieldname, {}), row)

	new = frappe.new_doc(doc.doctype)
	fill(new, doc)
	return new


def copy_of(name: str, way: str):
	"""A copy of the stored invoice made in the way, not saved."""
	doc = frappe.get_doc("Sales Invoice", name)
	if way in (AMEND, DUPLICATE):
		new = form_copy(doc, way == AMEND)
	else:
		new = frappe.copy_doc(doc, ignore_no_copy=way != AUTO_REPEAT)
		new.docstatus = 0
		for row in new.get_all_children():
			row.docstatus = 0
	if way in AMENDMENTS:
		new.amended_from = name
	return new.update({"payment_schedule": [], "set_posting_time": 1, "posting_date": DATE, "due_date": DATE})


def set_category(doc, category: str, rate: float | None = None) -> None:
	"""The tax category with the VAT rows of its template, the first at the rate when one is given."""
	template = f"{category} - VSS"
	rows = []
	if frappe.db.exists("Sales Taxes and Charges Template", template):
		rows = frappe.get_doc("Sales Taxes and Charges Template", template).taxes
	doc.update({"tax_category": category, "taxes_and_charges": template if rows else None, "taxes": []})
	for row in rows:
		doc.append("taxes", {field: row.get(field) for field in TAX_FIELDS})
	if rate is not None:
		doc.taxes[0].rate = rate


def stored(doc) -> tuple:
	"""The values written by the submission: the country, the proof, and per row the kind with the facts."""
	rows = [[row.get(field) or "" for field in STORED_FACTS.values()] for row in doc.items]
	return doc.get(STORED_COUNTRY_FIELD), doc.get(STORED_PROOF_FIELD), rows


def reported(name: str) -> list[tuple]:
	"""(country of the customer, place, expected category) of the lines in the report of the threshold."""
	_columns, rows, _note = place_of_supply_threshold_malta.execute(
		{"company": "MC Test Sale", "year": 2026, "show_invoices": 1}
	)
	return [(r["country"], r["place"], r["expected"]) for r in rows if r.get("voucher_no") == name]


class TestInvoiceCopies(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		base.TestSaleBooks.setUpClass.__func__(cls)

	def setUp(self):
		frappe.set_user("Administrator")

	def stopped(self, doc) -> str:
		"""The message of the stopped submission."""
		frappe.db.savepoint("mc_stopped")
		with self.assertRaises(frappe.ValidationError) as caught:
			doc.submit()
		frappe.db.rollback(save_point="mc_stopped")
		return str(caught.exception)

	def copies(self, name: str, ways: tuple = (*DUPLICATES, *AMENDMENTS)):
		"""Each way with a saved copy of the invoice, which is cancelled before its first amendment. The changes of a
		copy are rolled back before the next one."""
		for way in ways:
			if way in AMENDMENTS and frappe.db.get_value("Sales Invoice", name, "docstatus") == 1:
				frappe.get_doc("Sales Invoice", name).cancel()
			frappe.db.savepoint("mc_copy")
			doc = copy_of(name, way)
			doc.insert()
			self.assertEqual(stored(doc), (None, 0, [[""] * len(STORED_FACTS)] * len(doc.items)), way)
			yield way, doc
			frappe.db.rollback(save_point="mc_copy")

	def follows(self, doc, former: str, expected: str, rate: float | None = None) -> str:
		"""Asserts that a submission in the former category is stopped with the expected one named and that one in the
		expected category passes; returns the message of the stop."""
		self.assertEqual(doc.tax_category, former)
		message = self.stopped(doc)
		self.assertIn(f"expected tax category {expected}", message)
		doc.reload()
		set_category(doc, expected, rate)
		doc.save()
		doc.submit()
		return message

	def test_kind_and_rule_of_the_item_changed(self):
		"""Two services taxed in Malta, their Items set afterwards to an electronic service above the threshold and to a
		long-term hire: both rows of each copy take place in Germany."""
		with rolled_back():
			goods = invoice(
				"cp0",
				self.company,
				"2026-01-05",
				self.consumer,
				UNION_GOODS,
				[(GOODS_ITEM, 12000)],
				**{DISPATCHED_FIELD: 1},
			)
			goods.taxes[0].rate = 19
			goods.save()
			goods.submit()
			name = submitted(
				"cp1", self.company, DATE, self.consumer, MALTA_18, [(PLAIN, 300), (SERVICE, 100)]
			)
			first = frappe.get_doc("Sales Invoice", name)
			self.assertEqual(stored(first), ("Germany", 0, [[SERVICES, "", "", "", ""]] * 2))
			self.assertEqual([row.get(SUPPLY_KIND_FIELD) or "" for row in first.items], ["", ""])
			frappe.db.set_value("Item", PLAIN, SUPPLY_KIND_FIELD, TBE)
			frappe.db.set_value("Item", SERVICE, SERVICE_RULE_FIELD, LONG_HIRE)
			self.assertEqual(reported(name), [("DE", "Malta", MALTA_18)])
			for way, doc in self.copies(name):
				with self.subTest(way=way):
					message = self.follows(doc, MALTA_18, UNION, 19)
					self.assertIn(f"Rows 1 ({TBE}): place of supply DE", message)
					self.assertIn(f"Rows 2 ({SERVICES}): place of supply DE", message)
					self.assertEqual(
						stored(doc),
						("Germany", 0, [[TBE, "", "", "", ""], [SERVICES, LONG_HIRE, "", "", ""]]),
					)
					self.assertEqual(reported(doc.name), [("DE", "DE", UNION)] * 2)

	def test_exemption_of_the_item_changed_beside_an_entered_kind(self):
		"""A row entered as a service of an Item set afterwards to an exempt electronic service: each copy keeps the
		entered kind and has the exemption of the Item."""
		with rolled_back():
			items = [(PLAIN, 50, {SUPPLY_KIND_FIELD: SERVICES})]
			name = submitted("cp2", self.company, DATE, self.consumer, MALTA_18, items)
			changed = {
				SUPPLY_KIND_FIELD: TBE,
				EXEMPTION_FIELD: WITHOUT_CREDIT,
				EXEMPTION_ITEM_FIELD: "item 9",
			}
			frappe.db.set_value("Item", PLAIN, changed)
			for way, doc in self.copies(name):
				with self.subTest(way=way):
					self.follows(doc, MALTA_18, BOX_21)
					(row,) = doc.items
					entered = [row.get(field) or "" for field in (SUPPLY_KIND_FIELD, *ITEM_FACTS)]
					self.assertEqual(entered, [SERVICES, "", "", "", ""])
					self.assertEqual(stored(doc)[2], [[SERVICES, "", "", WITHOUT_CREDIT, "item 9"]])

	def test_evidence_corrected(self):
		"""A hire to a customer without an address, whose evidence is corrected after the submission from Germany to the
		United States: the invoice keeps the country, each copy follows the evidence, and a country entered on the draft
		precedes it."""

		def evidence(country: str) -> list[dict]:
			return [{"evidence": "Billing address", "country": country, "provided_by": "Customer"}]

		with rolled_back():
			customer = frappe.get_doc(
				{"doctype": "Customer", "customer_name": "MC Test Sale No Address"}
			).insert()
			doc = invoice(
				"cp3",
				self.company,
				DATE,
				customer.name,
				UNION,
				[(SERVICE, 100, HIRE)],
				**{EVIDENCE_FIELD: evidence("Germany")},
			)
			self.assertFalse(doc.customer_address)
			doc.taxes[0].rate = 19
			doc.save()
			doc.submit()
			doc.set(EVIDENCE_FIELD, evidence("United States"))
			doc.save()
			self.assertEqual(reported(doc.name), [("DE", "DE", UNION)])
			for way, new in self.copies(doc.name):
				with self.subTest(way=way):
					self.assertFalse(new.get(CUSTOMER_COUNTRY_FIELD))
					message = self.follows(new, UNION, OUTSIDE)
					self.assertIn("place of supply outside the EU", message)
					self.assertEqual(new.get(STORED_COUNTRY_FIELD), "United States")
					self.assertEqual(reported(new.name), [("US", "Outside the EU", OUTSIDE)])
			for way, new in self.copies(doc.name, (AUTO_REPEAT, AMEND)):
				with self.subTest(way=way):
					new.set(CUSTOMER_COUNTRY_FIELD, "Germany")
					new.submit()
					entered = (new.get(CUSTOMER_COUNTRY_FIELD), new.get(STORED_COUNTRY_FIELD))
					self.assertEqual(entered, ("Germany", "Germany"))
					self.assertEqual(reported(new.name), [("DE", "DE", UNION)])

	def test_address_changed(self):
		"""A hire whose country the user corrected to Italy after the submission, with the address moved afterwards to
		the United States: the invoice keeps Italy, each copy follows the address, and the entered country is removed at
		its submission."""
		with rolled_back():
			doc = invoice("cp4", self.company, DATE, self.consumer, UNION, [(SERVICE, 100, HIRE)])
			doc.taxes[0].rate = 19
			doc.save()
			doc.submit()
			doc.set(CUSTOMER_COUNTRY_FIELD, "Italy")
			doc.save()
			frappe.db.set_value("Address", doc.customer_address, "country", "United States")
			self.assertEqual(reported(doc.name), [("IT", "IT", UNION)])
			for way, new in self.copies(doc.name):
				with self.subTest(way=way):
					copied = "Italy" if way not in (DUPLICATE, AUTO_REPEAT) else None
					self.assertEqual(new.get(CUSTOMER_COUNTRY_FIELD), copied)
					self.follows(new, UNION, OUTSIDE)
					entered = (new.get(CUSTOMER_COUNTRY_FIELD), new.get(STORED_COUNTRY_FIELD))
					self.assertEqual(entered, (None, "United States"))

	def test_proof_of_the_business_status_removed(self):
		"""A service to a customer in the United States with a proof on the Customer, removed after the submission: the
		invoice keeps its place, each copy is a sale to a consumer in Malta unless the proof is entered on it."""
		with rolled_back():
			customer = ensure_customer("business_us")
			frappe.db.set_value("Customer", customer, {"tax_id": None, PROOF_FIELD: 1})
			name = submitted("cp5", self.company, DATE, customer, OUTSIDE, [(SERVICE, 100)])
			first = frappe.get_doc("Sales Invoice", name)
			self.assertEqual((first.get(PROOF_FIELD), first.get(STORED_PROOF_FIELD)), (0, 1))
			frappe.db.set_value("Customer", customer, PROOF_FIELD, 0)
			self.assertEqual(reported(name), [("US", "Outside the EU", OUTSIDE)])
			for way, doc in self.copies(name):
				with self.subTest(way=way):
					self.follows(doc, OUTSIDE, MALTA_18)
					self.assertEqual(doc.get(STORED_PROOF_FIELD), 0)
			for way, doc in self.copies(name, (DUPLICATE, AMEND)):
				with self.subTest(way=way):
					doc.set(PROOF_FIELD, 1)
					doc.submit()
					self.assertEqual(doc.get(STORED_PROOF_FIELD), 1)

	def test_draft_with_values_of_a_submission(self):
		"""Values of an earlier submission in the fields of a draft count neither at the check nor in the values written,
		and a submission without the validation leaves the fields empty."""
		with rolled_back():
			doc = invoice("cp6", self.company, DATE, self.consumer, UNION, [(SERVICE, 100, HIRE)])
			former = {STORED_COUNTRY_FIELD: "United States", STORED_PROOF_FIELD: 1}
			facts = dict(zip(STORED_FACTS.values(), (TBE, "", "", WITHOUT_CREDIT, "item 9"), strict=True))
			doc.update(former)
			doc.items[0].update(facts)
			sale.check_submission(doc)
			sale.store_customer_facts(doc)
			sale.store_item_facts(doc)
			self.assertEqual(stored(doc), ("Germany", 0, [[SERVICES, LONG_HIRE, "", "", ""]]))
			doc.update(former)
			doc.items[0].update(facts)
			doc.flags.ignore_validate = True
			doc.submit()
			doc.reload()
			self.assertEqual(stored(doc), (None, 0, [[""] * len(STORED_FACTS)]))
			self.assertEqual(reported(doc.name), [("DE", "DE", UNION)])
