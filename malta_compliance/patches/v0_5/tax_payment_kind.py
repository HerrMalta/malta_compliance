"""Recording tax payments from the report "Tax Payments Malta" (docs/income-tax.md): the Journal Entry Account field
"Malta Tax Payment Kind"."""

from malta_compliance.setup import tax


def execute():
	tax.ensure_custom_fields()
