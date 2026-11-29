"""The place of supply and the Union scheme (docs/oss.md): the fields of Item, Sales Invoice Item and Sales Invoice,
the tax categories of the Union scheme, and on every company with the chart of the app the account 2230 Output VAT
OSS with the Union scheme templates (Article 10 for a company holding Article 10 templates, Article 11 for one whose
Malta VAT Registration names Article 11), and the VAT rates of the Member States of consumption.
"""

import frappe

from malta_compliance.patches.v0_5.vat_categories import has_templates
from malta_compliance.setup import oss, vat
from malta_compliance.setup.company import ensure_chart_accounts
from malta_compliance.vat import registration


def has_chart(company: str) -> bool:
	return bool(frappe.db.exists("Account", {"company": company, "account_number": "2210", "is_group": 0}))


def is_article_11(company: str) -> bool:
	record = registration.get(company)
	return bool(record and registration.rows(record, registration.ARTICLE_11))


def execute():
	vat.ensure_custom_fields()
	vat.ensure_tax_categories()
	frappe.db.commit()
	for company in frappe.get_all("Company", pluck="name"):
		article_10 = has_templates(company)
		if not has_chart(company) or not (article_10 or is_article_11(company)):
			print(f"malta_compliance: company {company} without the VAT setup of the app; no Union scheme templates")
			continue
		try:
			accounts = ensure_chart_accounts(company)
			created = vat.ensure_templates(company) if article_10 else []
			created += vat.ensure_union_templates(company)
		except frappe.ValidationError as e:
			frappe.db.rollback()
			print(f"malta_compliance: Union scheme setup not added for company {company}: {e}")
			continue
		frappe.db.commit()
		print(f"malta_compliance: company {company}: accounts added {accounts}, templates added {created}")
	oss.sync_rates()
