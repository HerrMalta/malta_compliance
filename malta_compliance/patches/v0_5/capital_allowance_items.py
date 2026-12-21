"""The VAT facts of the setup Items of capital allowances on a site updated from an earlier version: the kind Services
on the Items of intangible assets and the exemption of the Fifth Schedule, Part Two, item 1(2) on the Items of
immovable property (setup/capital_allowances.py, vat_facts), each written only on an Item whose fields of these facts
are empty.
"""

from malta_compliance.setup import capital_allowances, vat


def execute():
	vat.ensure_custom_fields()
	changed = capital_allowances.fill_vat_facts()
	if changed:
		print(f"malta_compliance: VAT facts set on the Items {', '.join(changed)}")
