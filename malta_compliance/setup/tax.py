"""Field of the tax payments (docs/income-tax.md): the kind of a payment on a row of a Journal Entry on the accounts
3210 Income Tax Payments and 3220 Social Security Contributions. "Record Payment" of the report "Tax Payments Malta"
sets it; it can also be chosen by hand, and changed after the entry is submitted. A row without a kind receives one
by account and amount (tax/taxpayer.py, classify)."""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from malta_compliance.tax import books
from malta_compliance.tax import year as tax_year

KINDS = (
	tax_year.PROVISIONAL_TAX,
	tax_year.PROVISIONAL_TAX_PRECEDING,
	tax_year.SETTLEMENT_PRECEDING,
	tax_year.CLASS2,
	tax_year.CLASS2_PRECEDING,
)

CUSTOM_FIELDS = {
	"Journal Entry Account": [
		{
			"fieldname": books.KIND_FIELD,
			"label": "Malta Tax Payment Kind",
			"fieldtype": "Select",
			"options": "\n".join(("", *KINDS)),
			"insert_after": "account",
			"depends_on": (
				f"eval:/^({books.INCOME_TAX_PAYMENTS}|{books.CLASS2_PAYMENTS}) /.test(doc.account || '')"
			),
			"allow_on_submit": 1,
			"no_copy": 1,
			"description": (
				"Kind of the payment for the reports of the Malta app. Empty: on 3220 a Class 2 contribution of the "
				"year; on 3210 provisional tax when the amount equals an instalment, otherwise the settlement of the "
				"preceding year."
			),
		}
	]
}


def ensure_custom_fields() -> None:
	create_custom_fields(CUSTOM_FIELDS, update=True)
	frappe.db.commit()


def after_install() -> None:
	ensure_custom_fields()
