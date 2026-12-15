import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate

from malta_compliance.obligations import rules


class MaltaDeclaration(Document):
	"""A declaration submitted to MTCA (docs/tax-calendar.md): its kind, the company or, for the income tax return,
	the Malta Taxpayer, the period, the date and reference of the submission and the printout. The report "Tax
	Calendar Malta" shows the declaration of the same kind, party and period as done."""

	def validate(self):
		first, last = getdate(self.period_from), getdate(self.period_to)
		if last < first:
			frappe.throw(_("The period ends before it starts."))
		if self.kind == rules.INCOME_TAX_RETURN:
			self.company = None
		else:
			self.taxpayer = None
		self.due_date = rules.declaration_due(self.kind, first, last)
		if self.submitted_on and getdate(self.submitted_on) < last and self.kind != rules.INCOME_TAX_RETURN:
			frappe.msgprint(_("The submission date lies before the end of the period."), indicator="orange")
		duplicate = frappe.db.exists(
			self.doctype,
			{
				"kind": self.kind,
				"company": self.company,
				"taxpayer": self.taxpayer,
				"period_from": first,
				"period_to": last,
				"name": ["!=", self.name],
			},
		)
		if duplicate:
			frappe.throw(_("{0} records the same declaration and period.").format(duplicate))
