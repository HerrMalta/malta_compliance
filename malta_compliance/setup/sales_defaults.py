"""Set the company sales template in ERPNext from its current domestic VAT registration."""

import frappe
from frappe.utils import getdate

from malta_compliance.setup.vat import ensure_template
from malta_compliance.vat import registration
from malta_compliance.vat.categories import CATEGORIES, RATE_KINDS, SALES, TEMPLATE_ACCOUNTS

TEMPLATE = "Sales Taxes and Charges Template"
STANDARD = RATE_KINDS[0][18]
GOODS = "VAT Art 11 Box 1 Sale of goods"
SERVICES = "VAT Art 11 Box 2 Services in Malta"


def sync_all():
	"""Apply dated registration changes, including those that start after a registration was saved."""
	for company in frappe.get_all(registration.DOCTYPE, pluck="name"):
		if doc := registration.get(company):
			sync(doc)


def sync(doc, method=None):
	"""Use the active article, never a future period or a purchase registration.

	Keep a manually selected alternative. Only switch a default between the managed domestic categories.
	Disabled templates stay disabled.
	"""
	article = None if method == "on_trash" else registration.article_on(doc, getdate())
	company = doc.company
	current = frappe.db.get_value(
		TEMPLATE,
		{"company": company, "is_default": 1},
		["name", "title", "tax_category", "disabled"],
		as_dict=True,
	)
	managed = (
		current and current.title == current.tax_category and current.title in (STANDARD, GOODS, SERVICES)
	)
	if article == registration.ARTICLE_11:
		# Both templates carry the category for the declaration, with no VAT charged.
		for category in (GOODS, SERVICES):
			ensure_domestic(company, category)
		category = GOODS if doc.activity == "Supply of goods" else SERVICES
		if managed and not current.disabled and current.tax_category in (GOODS, SERVICES):
			previous = doc.get_doc_before_save()
			if not previous or previous.activity == doc.activity:
				return
	elif article == registration.ARTICLE_10:
		category = STANDARD
		ensure_domestic(company, category)
	else:
		category = None

	if current and not managed:
		return
	name = enabled_template(company, category) if category else None
	if current and current.name == name:
		return
	if name:
		template = frappe.get_doc(TEMPLATE, name)
		template.is_default = 1
		# ERPNext unsets the previous default for this company as part of validation.
		template.save(ignore_permissions=True)
	elif current:
		# Never leave a default from the previous article after a registration ends.
		frappe.db.set_value(TEMPLATE, current.name, "is_default", 0)


def enabled_template(company, category):
	return frappe.db.get_value(
		TEMPLATE, {"company": company, "title": category, "tax_category": category, "disabled": 0}
	)


def ensure_domestic(company, category):
	if frappe.db.exists(TEMPLATE, {"company": company, "title": category, "tax_category": category}):
		return
	if not frappe.db.exists("Tax Category", {"name": category, "disabled": 0}):
		return
	rows = ()
	if category == STANDARD:
		account = {
			"company": company,
			"account_number": TEMPLATE_ACCOUNTS["output"],
			"is_group": 0,
			"disabled": 0,
		}
		if not frappe.db.exists("Account", account):
			return
		rows = next(
			rows for title, direction, _, rows in CATEGORIES if direction == SALES and title == STANDARD
		)
	ensure_template(company, category, SALES, rows)
