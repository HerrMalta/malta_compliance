"""The tax categories of every Maltese rate (vat/categories.py) and the Item Tax Templates of the rates: on every
company holding Article 10 templates of the app the missing Article 10 templates, on every company holding Article 12
templates of the app the missing Article 12 templates, and on both the Item Tax Templates "Malta VAT <rate>%". When a
company holds them, ERPNext's "Automatically add Taxes and Charges from Item Tax Template" is switched off. A company
without templates of the app receives the categories only.
"""

import frappe

from malta_compliance.patches.v0_5.vat_categories import has_templates
from malta_compliance.setup import vat
from malta_compliance.setup.company import ensure_chart_accounts
from malta_compliance.vat.categories import ARTICLE_12


def has_article_12_templates(company: str) -> bool:
	titles = [category.title for category in ARTICLE_12]
	return bool(
		frappe.get_all(
			"Purchase Taxes and Charges Template",
			filters={"company": company, "tax_category": ["in", titles]},
			limit=1,
		)
	)


def execute():
	vat.ensure_tax_categories()
	frappe.db.commit()
	with_rates = False
	for company in frappe.get_all("Company", pluck="name"):
		article_10, article_12 = has_templates(company), has_article_12_templates(company)
		if not (article_10 or article_12):
			print(f"malta_compliance: company {company} holds no VAT templates of the app; none added")
			continue
		try:
			accounts = ensure_chart_accounts(company)
			created = vat.ensure_templates(company) if article_10 else []
			if article_12:
				created += vat.ensure_article_12_templates(company)
			created += vat.ensure_item_tax_templates(company)
		except frappe.ValidationError as e:
			frappe.db.rollback()
			print(f"malta_compliance: VAT templates not added for company {company}: {e}")
			continue
		frappe.db.commit()
		with_rates = True
		print(f"malta_compliance: company {company}: accounts added {accounts}, templates added {created}")
	if with_rates and vat.disable_taxes_from_item_tax_template():
		frappe.db.commit()
		print("malta_compliance: Automatically add Taxes and Charges from Item Tax Template switched off")
