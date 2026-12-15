import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate


class MaltaComplianceSettings(Document):
	"""Settings of the report "Tax Calendar Malta" (docs/tax-calendar.md): the first due date listed, the days of
	the "due soon" window, the online service of each kind of task and the due dates postponed by MTCA."""

	def validate(self):
		seen = set()
		for row in self.online_services:
			if row.task in seen:
				frappe.throw(_("Online Services, row {0}: {1} has a link already.").format(row.idx, row.task))
			seen.add(row.task)
		for row in self.postponed_due_dates:
			if getdate(row.postponed_to) <= getdate(row.due_by_law):
				frappe.throw(
					_("Postponed Due Dates, row {0}: the postponed date is not after the due date by law.").format(
						row.idx
					)
				)
