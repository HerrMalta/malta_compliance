"""Rights of the user in the reports, methods and lists of the app. frappe.get_all and SQL apply no permission rule, so
a report or method calls check_company before it reads the books of a company. The figures count every document of the
company; the name of a document not readable by the user, such as an invoice of a customer outside a User Permission,
is replaced or left out by the class Named.

A Malta Taxpayer, its Malta Tax Years and its income tax returns hold figures of every listed company. A user limited
to some companies reads such a record only when each company in it is one of them: record_permission, list_conditions
and file_conditions are the hooks of hooks.py for the record, for lists and for the list of its files. The controller
of a DocType or a table row with data of a company is a subclass of Record.
"""

import re
from collections import defaultdict
from functools import cached_property

import frappe
from frappe import _
from frappe.core.doctype.user_permission.user_permission import get_user_permissions
from frappe.model.document import Document
from frappe.permissions import get_allowed_docs_for_doctype

TAXPAYER = "Malta Taxpayer"
TAX_YEAR = "Malta Tax Year"
DECLARATION = "Malta Declaration"
# Child DocType with the companies of a Malta Taxpayer and of a Malta Tax Year.
COMPANIES = "Malta Tax Year Company"
# Names listed in a note before the rest is counted.
MAX_NAMES = 10


class Record(Document):
	"""Controller of a record or row with figures of a company. An access requires the permission on the stored records
	behind the document as well as on its present values."""

	def load_from_db(self):
		"""Keeps the name of the record read in flags: Document.update changes the name, but not the flags."""
		super().load_from_db()
		self.flags.read_as = self.name
		return self

	def has_permission(self, permtype="read", *, debug=False, user=None) -> bool:
		if not super().has_permission(permtype, debug=debug, user=user):
			return False
		return bool(self.flags.ignore_permissions) or all(
			frappe.has_permission(doctype, permtype, name, user, debug=debug)
			for doctype, name in self.stored()
		)

	def stored(self) -> set[tuple[str, str]]:
		"""(doctype, name) of the records in the database read or overwritten by this one; of a row, its record."""
		names = {name for name in (self.name, self.flags.read_as) if name}
		if self.meta.istable:
			return stored_parents(self.doctype, names)
		found = {(self.doctype, name) for name in names if frappe.db.exists(self.doctype, name)}
		rows = defaultdict(set)
		for row in self.get_all_children():
			if row.name:
				rows[row.doctype].add(row.name)
		return found.union(*(stored_parents(doctype, names) for doctype, names in rows.items()))


def stored_parents(doctype: str, names: set[str]) -> set[tuple[str, str]]:
	"""(doctype, name) of the records of the stored rows with these names."""
	rows = frappe.get_all(doctype, {"name": ["in", list(names)]}, ["parenttype", "parent"], as_list=True)
	return {tuple(row) for row in rows}


def check_company(company: str) -> None:
	"""Refuses a company not found or not readable by the user under its User Permissions, with the same error."""
	if not company or not isinstance(company, str):
		frappe.throw(_("Company {0} not found.").format(company))
	if not frappe.db.exists("Company", company) or not frappe.has_permission("Company", "read", company):
		frappe.throw(
			_("Company {0} not found or not readable by the user.").format(company), frappe.PermissionError
		)


def read_record(doctype: str, name: str) -> Document:
	"""The record of this name, refused when not readable by the user. A list or a condition from the filter of a
	report is refused as well, because it would select another record."""
	if not name or not isinstance(name, str):
		frappe.throw(_("{0} {1} not found.").format(_(doctype), name))
	doc = frappe.get_doc(doctype, name)
	if not doc.has_permission("read"):
		text = _("{0} {1} is not readable by the user.").format(_(doctype), name)
		frappe.throw(text, frappe.PermissionError)
	return doc


def readable(doctype: str, company: str, names) -> set[str]:
	"""The documents of the company among names readable by the user, by the permission rules of a list of the
	doctype (roles, User Permissions, permission query conditions)."""
	names = list({name for name in names if name})
	if not names or not frappe.has_permission(doctype, "read"):
		return set()
	return set(
		frappe.get_list(
			doctype,
			filters={"company": company, "name": ["in", names]},
			pluck="name",
			limit_page_length=0,
		)
	)


def listed(names: list[str], hidden: int = 0, limit: int | None = MAX_NAMES) -> str:
	"""At most limit names, then the number of further names and of the names of documents not readable by the
	user."""
	text = ", ".join(names[:limit])
	if limit is not None and len(names) > limit:
		text += " " + _("and {0} more").format(len(names) - limit)
	if hidden:
		text += (" " + _("and") + " " if text else "") + _("{0} not readable by the user").format(hidden)
	return text


class Named:
	"""The documents of a company named in the answer of a report or method. "(doctype, name) in" the object is True
	for a document readable by the user. hidden: the names readable under none of the doctypes given for them."""

	def __init__(self, company: str, documents):
		"""documents: (doctype, name) of each document; a name of unknown doctype is given with every possible one."""
		names = defaultdict(set)
		for doctype, name in documents:
			names[doctype].add(name)
		self._readable = {
			(doctype, name) for doctype, found in names.items() for name in readable(doctype, company, found)
		}
		every = {name for found in names.values() for name in found if name}
		self.hidden = every - {name for _doctype, name in self._readable}

	def __contains__(self, document: tuple[str, str]) -> bool:
		return document in self._readable

	@cached_property
	def _pattern(self):
		names = sorted(self.hidden, key=len, reverse=True)
		return re.compile(rf"(?<![\w-])(?:{'|'.join(map(re.escape, names))})(?![\w-])")

	def text(self, line: str) -> str:
		"""The line with each hidden name replaced."""
		return self._pattern.sub(_("a document not readable by the user"), line) if self.hidden else line

	def listed(self, names: list[str], texts: list[str] | None = None, limit: int | None = MAX_NAMES) -> str:
		"""listed() of the names, or of the texts given for them in the same order."""
		shown = [text for name, text in zip(names, texts or names, strict=True) if name not in self.hidden]
		return listed(shown, len(names) - len(shown), limit)


def left_out(rows: int) -> list[str]:
	"""The note on the rows of a report left out for the rights of the user; empty without such rows."""
	if not rows:
		return []
	return [
		_("Rows left out ({0}): documents not readable by the user; the figures of the report count them.").format(rows)
	]


def allowed_companies(user: str | None, doctype: str) -> list[str]:
	"""The companies the user is limited to in documents of the doctype; empty for a user without a limit."""
	return get_allowed_docs_for_doctype(get_user_permissions(user).get("Company", []), doctype)


def record_permission(doc, ptype=None, user=None, debug=False) -> bool:
	"""Hook has_permission of a record naming a Malta Taxpayer: False when the taxpayer lists a company outside the
	limit of the user. Frappe itself checks the companies in the rows of the record."""
	allowed = allowed_companies(user, TAXPAYER)
	if not allowed or not doc.get("taxpayer"):
		return True
	return not frappe.db.exists(
		COMPANIES, {"parenttype": TAXPAYER, "parent": doc.taxpayer, "company": ["not in", allowed]}
	)


def list_conditions(user: str | None = None, doctype: str | None = None) -> str:
	"""Hook permission_query_conditions of Malta Taxpayer, Malta Tax Year and Malta Declaration: the SQL condition of
	the records whose rows and whose taxpayer list no company outside the limit of the user. Frappe applies it to
	the lists of the child rows as well."""
	columns = [("name", doctype)] if doctype in (TAXPAYER, TAX_YEAR) else []
	if doctype != TAXPAYER:
		columns.append(("taxpayer", TAXPAYER))
	conditions = []
	for column, parent in columns:
		allowed = allowed_companies(user, parent)
		if allowed:
			names = ", ".join(frappe.db.escape(company) for company in allowed)
			conditions.append(
				f"ifnull(`tab{doctype}`.`{column}`, '') not in (select `parent` from `tab{COMPANIES}` "
				f"where `parenttype` = {frappe.db.escape(parent)} and `company` not in ({names}))"
			)
	return " and ".join(conditions)


def file_conditions(user: str | None = None, doctype: str | None = None) -> str:
	"""Hook permission_query_conditions of File, beside the one of Frappe: the SQL condition of the files at no record
	left out by list_conditions; empty for a user without a limit on companies."""
	conditions = []
	for attached in (TAXPAYER, TAX_YEAR, DECLARATION):
		condition = list_conditions(user, attached)
		if condition:
			conditions.append(
				f"(ifnull(`tabFile`.`attached_to_doctype`, '') != '{attached}' "
				"or ifnull(`tabFile`.`attached_to_name`, '') "
				f"in (select `name` from `tab{attached}` where {condition}))"
			)
	return " and ".join(conditions)
