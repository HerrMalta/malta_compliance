"""The place of supply of every sale (docs/place-of-supply.md): the fields of the facts on Item, Sales Invoice Item,
Sales Invoice and Customer, the option for distance sales of goods on the Malta VAT Registration, the tax categories
"VAT Art 11 Box 1 Goods outside Malta" and "VAT Art 11 Box 2 Sale of capital asset", and the customer's country on
each submitted Sales Invoice without one, from its address as at the update. The rows of these invoices are left
without stored facts and follow their kind of supply, copied from the Item by version 0.5.8 and earlier or entered, and
the present values of their Items.
"""

from malta_compliance.setup import vat
from malta_compliance.vat import oss_books


def execute():
	vat.ensure_custom_fields()
	vat.ensure_tax_categories()
	oss_books.store_countries()
