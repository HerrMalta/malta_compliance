"""Malta VAT setup: the tax categories of vat/categories.py, per company the sales and purchase tax templates of a
registration under Article 10 or the purchase tax templates of a registration under Article 12, the sales templates
of the Union scheme, the Item Tax Templates of the Maltese rates for lines at another rate than their invoice's
category, the record "Malta VAT Registration" of a company, the Journal Entry fields of the VAT
settlement (vat/settlement.py) and the fields of the place of supply (docs/oss.md): the kind of supply of an Item
and of a Sales Invoice Item, and on a Sales Invoice the dispatch of goods from Malta, the evidence of the
customer's location and the triangular trade of the recapitulative statement. An Article 11 company charges no VAT
and books purchases gross, so its own categories have no templates, except those of the Union scheme."""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from malta_compliance.vat import books, oss_rules, registration
from malta_compliance.vat.categories import (
	ARTICLE_11,
	ARTICLE_12,
	BASE,
	CATEGORIES,
	COST,
	ITEM_TAX_ACCOUNTS,
	ITEM_TAX_RATES,
	PURCHASE,
	SALES,
	TEMPLATE_ACCOUNTS,
	UNION,
	UNION_ACCOUNT,
)
from malta_compliance.vat.return_form import LINE

SUPPLY_KIND_FIELD = "mc_supply_kind"
DISPATCHED_FIELD = "mc_dispatched_from_malta"
EVIDENCE_FIELD = "mc_location_evidence"
TRIANGULAR_FIELD = "mc_triangular_trade"
# Options of the kind of supply, with an empty first option.
KIND_OPTIONS = "\n".join(("", *oss_rules.KINDS))
SUPPLY_KIND_DESCRIPTION = (
	"Kind of supply for the place of supply to consumers in other Member States (VAT Act, Third Schedule): "
	"telecommunications, broadcasting or electronic services such as software and its updates supplied over the "
	"internet, goods, or other services. Empty: Goods for a stock item, otherwise Services."
)

CUSTOM_FIELDS = {
	"Journal Entry": [
		{
			"fieldname": books.FROM_FIELD,
			"label": "VAT Return From",
			"fieldtype": "Date",
			"insert_after": "user_remark",
			"read_only": 1,
			"no_copy": 1,
			"description": "First day of the VAT return period settled by this entry",
		},
		{
			"fieldname": books.TO_FIELD,
			"label": "VAT Return To",
			"fieldtype": "Date",
			"insert_after": books.FROM_FIELD,
			"read_only": 1,
			"no_copy": 1,
			"description": "Last day of the VAT return period settled by this entry",
		},
	],
	"Item": [
		{
			"fieldname": SUPPLY_KIND_FIELD,
			"label": "Malta Supply Kind",
			"fieldtype": "Select",
			"options": KIND_OPTIONS,
			"insert_after": "is_stock_item",
			"description": SUPPLY_KIND_DESCRIPTION,
		}
	],
	"Sales Invoice Item": [
		{
			"fieldname": SUPPLY_KIND_FIELD,
			"label": "Malta Supply Kind",
			"fieldtype": "Select",
			"options": KIND_OPTIONS,
			"insert_after": "item_group",
			"fetch_from": f"item_code.{SUPPLY_KIND_FIELD}",
			"fetch_if_empty": 1,
			"description": SUPPLY_KIND_DESCRIPTION,
		}
	],
	"Sales Invoice": [
		{
			"fieldname": "mc_place_of_supply_section",
			"label": "Place of Supply",
			"fieldtype": "Section Break",
			"insert_after": "company_contact_person",
			"collapsible": 1,
			"description": "Place of supply to consumers in other Member States (docs/oss.md of the app Malta Compliance).",
		},
		{
			"fieldname": DISPATCHED_FIELD,
			"label": "Goods Dispatched from Malta to the Customer",
			"fieldtype": "Check",
			"insert_after": "mc_place_of_supply_section",
			"description": "Goods dispatched or transported by or for the seller from Malta to the customer in another "
			"Member State: a distance sale when the customer is a consumer.",
		},
		{
			"fieldname": EVIDENCE_FIELD,
			"label": "Evidence of the Customer's Location",
			"fieldtype": "Table",
			"options": "Malta Location Evidence",
			"insert_after": DISPATCHED_FIELD,
			"allow_on_submit": 1,
			"description": "For telecommunications, broadcasting or electronic services to a consumer: two items naming "
			"the same country, or one item from a third party (Regulation (EU) No 282/2011, art. 24b and 24f).",
		},
		{
			"fieldname": TRIANGULAR_FIELD,
			"label": "Triangular Trade",
			"fieldtype": "Check",
			"insert_after": EVIDENCE_FIELD,
			"description": "Goods acquired from a supplier in another Member State and transported from there directly "
			"to this customer in a third Member State, who is designated as liable for the VAT (VAT Act, Third "
			"Schedule, Part Three, item 2(2)). The recapitulative statement lists them with Triangular Trade YES.",
		},
	],
}


# Description of the row of a Union scheme template, whose rate each invoice sets.
UNION_DESCRIPTION = "VAT of the Member State of consumption"
# Suffix of the description of a template row by its account key.
DESCRIPTION = {
	"input_reverse": " reverse charge",
	"output_reverse": " reverse charge",
	COST: " not deductible",
}


def account(company: str, number: str) -> str:
	name = frappe.db.get_value("Account", {"company": company, "account_number": number, "is_group": 0})
	if not name:
		frappe.throw(f"Account {number} missing in company {company}")
	return name


def ensure_custom_fields() -> None:
	create_custom_fields(CUSTOM_FIELDS, update=True)
	frappe.db.commit()


def after_install() -> None:
	ensure_custom_fields()


def ensure_tax_categories() -> None:
	titles = [title for title, *_ in CATEGORIES] + [c.title for c in (*ARTICLE_11, *ARTICLE_12)]
	for title in titles:
		if not frappe.db.exists("Tax Category", title):
			frappe.get_doc({"doctype": "Tax Category", "title": title}).insert(ignore_permissions=True)


def ensure_template(company: str, title: str, direction: str, rows: tuple) -> str | None:
	"""Creates the template "<title> - <abbreviation>" of a category unless it exists; returns the name of a
	created template."""
	abbr = frappe.get_cached_value("Company", company, "abbr")
	cost_center = frappe.get_cached_value("Company", company, "cost_center")
	doctype = f"{direction} Taxes and Charges Template"
	if frappe.db.exists(doctype, f"{title} - {abbr}"):
		return None
	taxes = []
	for key, rate, add_deduct in rows:
		row = {
			"charge_type": "On Net Total",
			"account_head": account(company, TEMPLATE_ACCOUNTS[key]),
			"description": UNION_DESCRIPTION if key == UNION else f"VAT {rate}%" + DESCRIPTION.get(key, ""),
			"rate": rate,
			"cost_center": cost_center,
		}
		if direction == PURCHASE:
			row.update({"category": "Total", "add_deduct_tax": add_deduct})
		taxes.append(row)
	doc = frappe.get_doc(
		{"doctype": doctype, "title": title, "company": company, "tax_category": title, "taxes": taxes}
	)
	doc.insert(ignore_permissions=True)
	return doc.name


def ensure_templates(company: str) -> list[str]:
	"""Creates the missing Article 10 templates of a company; returns the names of the created templates."""
	created = [
		ensure_template(company, title, direction, rows)
		for title, direction, _targets, rows in CATEGORIES
		if rows
	]
	return [name for name in created if name]


def ensure_article_12_templates(company: str) -> list[str]:
	"""Creates the missing purchase templates of a registration under Article 12; returns the names of the created
	templates."""
	created = [ensure_template(company, c.title, PURCHASE, c.rows) for c in ARTICLE_12]
	return [name for name in created if name]


def ensure_union_templates(company: str) -> list[str]:
	"""Creates the missing sales templates of the Article 11 categories of the Union scheme where the company has the
	account 2230; returns the names of the created templates. The Article 10 ones are among ensure_templates."""
	if not frappe.db.exists("Account", {"company": company, "account_number": UNION_ACCOUNT, "is_group": 0}):
		return []
	created = [
		ensure_template(company, c.title, SALES, ((UNION, 0, "Add"),)) for c in ARTICLE_11 if c.union_scheme
	]
	return [name for name in created if name]


# Item Tax Template of a Maltese rate, "Malta VAT <rate>%" with the company's abbreviation.
ITEM_TAX_TITLE = "Malta VAT {rate}%"
AUTO_ADD = "add_taxes_from_item_tax_template"


def ensure_item_tax_templates(company: str) -> list[str]:
	"""Creates the missing Item Tax Templates of the Maltese rates (ITEM_TAX_RATES) of a company, each with its rate on
	the VAT accounts of ITEM_TAX_ACCOUNTS the company has; returns the names of the created templates. A line carrying
	one is taxed at its rate on every VAT row of the invoice, and the VAT return enters it in the category of the
	invoice's kind at that rate."""
	abbr = frappe.get_cached_value("Company", company, "abbr")
	accounts = [
		name
		for key in ITEM_TAX_ACCOUNTS
		if (
			name := frappe.db.get_value(
				"Account", {"company": company, "account_number": TEMPLATE_ACCOUNTS[key], "is_group": 0}
			)
		)
	]
	created = []
	for rate in ITEM_TAX_RATES:
		title = ITEM_TAX_TITLE.format(rate=rate)
		if frappe.db.exists("Item Tax Template", f"{title} - {abbr}"):
			continue
		doc = frappe.get_doc(
			{
				"doctype": "Item Tax Template",
				"title": title,
				"company": company,
				"taxes": [{"tax_type": name, "tax_rate": rate} for name in accounts],
			}
		)
		doc.insert(ignore_permissions=True)
		created.append(doc.name)
	return created


def disable_taxes_from_item_tax_template() -> bool:
	"""Switches off ERPNext's "Automatically add Taxes and Charges from Item Tax Template" (Accounts Settings, and the
	default read by the browser): the templates of the Maltese rates name every VAT account, and ERPNext would add a
	row for each one an invoice does not hold. Returns whether it was on."""
	if not frappe.db.get_single_value("Accounts Settings", AUTO_ADD):
		return False
	frappe.db.set_single_value("Accounts Settings", AUTO_ADD, 0)
	frappe.db.set_default(AUTO_ADD, 0)
	frappe.clear_cache()
	return True


def ensure_registration(
	company: str,
	vat_article: int,
	number: str | None = None,
	from_date: str | None = None,
	activity: str | None = None,
	article_12_number: str | None = None,
	article_12_from: str | None = None,
) -> bool:
	"""Creates the Malta VAT Registration of a company unless it exists: one registration under the article, and
	one under Article 12 where a number or a first day of it is given. Returns whether a record was created."""
	if frappe.db.exists(registration.DOCTYPE, company):
		return False
	rows = [{"article": f"Article {int(vat_article)}", "registration_number": number, "from_date": from_date}]
	if article_12_number or article_12_from:
		rows.append(
			{
				"article": registration.ARTICLE_12,
				"registration_number": article_12_number,
				"from_date": article_12_from,
			}
		)
	doc = frappe.get_doc({"doctype": registration.DOCTYPE, "company": company, "registrations": rows})
	if activity:
		doc.activity = activity
	doc.insert(ignore_permissions=True)
	return True


def setup_vat(company: str, vat_article: int, article_12: bool = False) -> list[str]:
	"""The tax categories and the templates of the registrations of a company, with the Item Tax Templates of the
	Maltese rates when the company charges or self-charges VAT; returns the names of the created templates."""
	ensure_tax_categories()
	created = ensure_templates(company) if int(vat_article) == 10 else ensure_union_templates(company)
	if article_12:
		created += ensure_article_12_templates(company)
	if int(vat_article) == 10 or article_12:
		created += ensure_item_tax_templates(company)
		disable_taxes_from_item_tax_template()
	return created


def boxes() -> dict[str, dict]:
	"""Boxes of the VAT return per tax category: the boxes of its tax base (net) and of its VAT (tax)."""
	return {
		title: {
			"direction": direction,
			"net": [LINE[line].base_box for line, _sub, _part in targets],
			"tax": [LINE[line].tax_box for line, _sub, part in targets if part != BASE],
		}
		for title, direction, targets, _rows in CATEGORIES
	}
