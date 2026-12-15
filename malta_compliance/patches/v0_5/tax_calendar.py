"""The tax calendar (docs/tax-calendar.md): every registration under Article 10 without a return period gets three
months, and every Malta VAT Registration without a basis of the recapitulative statements gets quarterly statements
when allowed, the values the report "Tax Calendar Malta" applies to empty fields.
"""

import frappe

from malta_compliance.vat import registration


def execute():
	frappe.db.sql(
		"""update `tabMalta VAT Registration Period` set return_months = '3'
		where article = %s and ifnull(return_months, '') = ''""",
		registration.ARTICLE_10,
	)
	frappe.db.sql(
		"""update `tabMalta VAT Registration` set recap_basis = %s where ifnull(recap_basis, '') = ''""",
		registration.RECAP_QUARTERLY,
	)
