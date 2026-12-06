import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, getdate

from malta_compliance.vat import recap_rules

TRANSFER = "Transfer of own goods"
CALL_OFF = "Call-off stock"


class MaltaRecapitulativeEntry(Document):
	"""A line of the recapitulative statement without a Sales Invoice (docs/recapitulative-statement.md): a transfer
	of own goods to another Member State, declared under the company's VAT number there with the value of the goods,
	or goods dispatched under call-off stock arrangements, declared with the number of the intended customer.
	Submitted entries enter the report "Recapitulative Statement Malta" of the period of their date."""

	def validate(self):
		on = getdate(self.posting_date)
		self.vat_number = check_number(self.vat_number, on, _("VAT Number"))
		self.party_name = (self.party_name or "").strip()
		if self.entry_type == TRANSFER:
			self.replaced_vat_number = ""
			if flt(self.goods_value) <= 0:
				frappe.throw(_("A transfer of own goods needs the value of the goods."))
		else:
			self.goods_value = 0
			if on < recap_rules.CALL_OFF_FROM:
				frappe.throw(
					_("Call-off stock arrangements apply from {0}.").format(
						frappe.format(recap_rules.CALL_OFF_FROM, {"fieldtype": "Date"})
					)
				)
			if self.replaced_vat_number:
				self.replaced_vat_number = check_number(self.replaced_vat_number, on, _("Replaced VAT Number"))


def check_number(value: str, on, label: str) -> str:
	"""The normalized VAT number; throws without the prefix of a Member State other than Malta on the date."""
	number = recap_rules.normalize(value)
	code = recap_rules.prefix(number)
	if not code or not recap_rules.is_member_state(code, on):
		frappe.throw(
			_("{0} {1} does not start with the prefix of a Member State other than Malta on {2}.").format(
				label, number, frappe.format(on, {"fieldtype": "Date"})
			)
		)
	if len(number) > recap_rules.MAX_VAT_NUMBER:
		frappe.throw(_("{0} has more than {1} characters.").format(label, recap_rules.MAX_VAT_NUMBER))
	return number
