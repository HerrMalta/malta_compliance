"""The VAT rates of the Member States of consumption shipped with the app (vat/oss_rates.json, from the Taxes in
Europe Database of the European Commission) in the DocType Malta OSS VAT Rate. Runs after every migration: a
period missing on the site is added; a period still open on the site that the shipped data closes receives its last
day; periods entered or changed on the site otherwise stay as they are.
"""

import json
import os

import frappe
from frappe.utils import flt, getdate

RATES_FILE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "vat", "oss_rates.json")
DOCTYPE = "Malta OSS VAT Rate"


def shipped() -> list[dict]:
	with open(RATES_FILE, encoding="utf-8") as f:
		return json.load(f)["rates"]


def sync_rates() -> dict:
	"""Adds the missing periods and closes the open ones; returns the counts."""
	if not frappe.db.exists("DocType", DOCTYPE):
		return {}
	added = closed = skipped = 0
	for row in shipped():
		name = f"{row['member_state']}-{row['valid_from']}"
		existing = frappe.db.get_value(
			DOCTYPE, name, ["valid_to", "standard_rate", "reduced_rates"], as_dict=True
		)
		if existing:
			if not existing.valid_to and row.get("valid_to") and flt(existing.standard_rate) == flt(row["standard_rate"]):
				frappe.db.set_value(DOCTYPE, name, "valid_to", getdate(row["valid_to"]), update_modified=False)
				closed += 1
			continue
		doc = frappe.get_doc({"doctype": DOCTYPE, **row})
		try:
			doc.insert(ignore_permissions=True)
			added += 1
		except frappe.ValidationError as e:
			frappe.clear_last_message()
			skipped += 1
			print(f"malta_compliance: OSS VAT rate {name} not added: {e}")
	frappe.db.commit()
	if added or closed or skipped:
		print(f"malta_compliance: OSS VAT rates added {added}, closed {closed}, skipped {skipped}")
	return {"added": added, "closed": closed, "skipped": skipped}
