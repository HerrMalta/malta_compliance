import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate

from malta_compliance.vat import oss_rules, registration


class MaltaVATRegistration(Document):
	"""VAT registrations of a company: under Article 10 or Article 11 with the dates of each, under Article 12 beside
	Article 11, under the Union scheme beside Article 10 or Article 12, and the option for the place of supply in the
	customer's Member State. The reports "VAT Declaration Article 11 Malta", "VAT Article 12 Malta", "OSS Return
	Malta" and "Place of Supply Threshold Malta" read it (docs/vat-articles-11-12.md, docs/oss.md)."""

	def validate(self):
		for row in self.registrations:
			first, last = registration.bounds(row)
			if last < first:
				frappe.throw(_("Row {0}: the registration ends before it starts").format(row.idx))
		for index, row in enumerate(self.registrations):
			first, last = registration.bounds(row)
			for other in self.registrations[index + 1 :]:
				other_first, other_last = registration.bounds(other)
				if not (first <= other_last and other_first <= last):
					continue
				pair = (row.article, other.article)
				excluded = pair in registration.EXCLUSIVE or pair[::-1] in registration.EXCLUSIVE
				if row.article == other.article or excluded:
					frappe.throw(
						_("Rows {0} and {1}: {2} and {3} cover the same days").format(
							row.idx, other.idx, row.article, other.article
						)
					)
		self.validate_union_scheme()
		self.validate_option()
		self.validate_return_periods()

	def validate_return_periods(self):
		for row in self.registrations:
			if row.article != registration.ARTICLE_10:
				row.return_months = None
				row.first_period_end = None
				continue
			if row.first_period_end:
				first, last = registration.bounds(row)
				end = getdate(row.first_period_end)
				if end < first or end > last:
					frappe.throw(
						_("Row {0}: the first return period ends outside the registration.").format(row.idx)
					)

	def validate_union_scheme(self):
		for row in registration.rows(self, registration.UNION_SCHEME):
			first, last = registration.bounds(row)
			if first < oss_rules.SCHEMES[0].first:
				frappe.throw(
					_("Row {0}: the Union scheme starts on {1}; enter the first day of the registration.").format(
						row.idx, oss_rules.SCHEMES[0].first
					)
				)
			gap = registration.uncovered(self, first, last, registration.IDENTIFIED)
			if gap:
				frappe.throw(
					_(
						"Row {0}: on {1} no registration under Article 10 or Article 12 gives the VAT identification "
						"number the Union scheme uses."
					).format(row.idx, gap)
				)

	def validate_option(self):
		if not self.option_from:
			if self.option_to:
				frappe.throw(_("The option has an end but no first day."))
			return
		first = getdate(self.option_from)
		if self.option_notified and first < oss_rules.option_earliest(getdate(self.option_notified)):
			frappe.throw(
				_("The option applies at the earliest {0} days after the notice, from {1}.").format(
					oss_rules.OPTION_NOTICE_DAYS, oss_rules.option_earliest(getdate(self.option_notified))
				)
			)
		if self.option_to and getdate(self.option_to) < oss_rules.option_last_binding_day(first):
			frappe.throw(
				_("The option binds for {0} calendar years, until {1} at least.").format(
					oss_rules.OPTION_YEARS, oss_rules.option_last_binding_day(first)
				)
			)
