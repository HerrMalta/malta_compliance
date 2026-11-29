from datetime import date

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, getdate


class MaltaOSSVATRate(Document):
	"""The VAT rates of a Member State of consumption for a period, read by the report "OSS Return Malta" to name
	the rate type of each rate (docs/oss.md). The app fills the periods from the Taxes in Europe Database of the
	European Commission; a later change is entered as a new period."""

	def validate(self):
		self.member_state = (self.member_state or "").strip().upper()
		if len(self.member_state) != 2:
			frappe.throw(_("The Member State is the VAT code of two letters, such as DE or EL."))
		first = getdate(self.valid_from)
		last = getdate(self.valid_to) if self.valid_to else date.max
		if last < first:
			frappe.throw(_("The period ends before it starts."))
		try:
			rates = reduced(self.reduced_rates, strict=True)
		except ValueError:
			frappe.throw(_("Reduced Rates are numbers separated by commas, such as 7 or 5.5, 10."))
		self.reduced_rates = ", ".join(f"{rate:g}" for rate in rates)
		for other in frappe.get_all(
			self.doctype,
			filters={"member_state": self.member_state, "name": ["!=", self.name or ""]},
			fields=["name", "valid_from", "valid_to"],
		):
			other_last = getdate(other.valid_to) if other.valid_to else date.max
			if getdate(other.valid_from) <= last and first <= other_last:
				frappe.throw(_("The period overlaps {0}.").format(other.name))


def reduced(text: str | None, strict: bool = False) -> list[float]:
	"""The reduced rates of a comma-separated text, sorted. strict: raise ValueError for a part that is no number."""
	rates = set()
	for part in (text or "").replace(";", ",").split(","):
		if not part.strip():
			continue
		if strict:
			rates.add(float(part.strip()))
		else:
			rates.add(flt(part))
	return sorted(rates)
