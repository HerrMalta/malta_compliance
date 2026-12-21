"""Compares the Maltese texts behind the rule registers (malta_compliance/assets/rules.py for capital allowances,
malta_compliance/tax/rules.py for income tax, provisional tax and Class 2 contributions, malta_compliance/vat/rules.py
for the VAT registrations under Articles 11 and 12, malta_compliance/vat/oss_rules.py for the place of supply and the
One Stop Shop, malta_compliance/vat/recap_rules.py for the recapitulative statement) and behind the VAT return with
the versions recorded in malta_compliance/assets/law_versions.json: the version date in the ELI path of
legislation.mt, or PUBLISHED for an amending instrument without consolidated versions, and the SHA-256 of the PDF.
The version path alone does not suffice; S.L. 123.01 keeps the version 2010-07-22 although it holds an amendment of
2018. The Class 2 tables of MTCA, the Budget speeches and the EU texts are not covered; mtca.gov.mt refuses automated
requests. Standard library only, no Frappe.

    python tools/law_check.py            exit code 1 and a Markdown summary on stdout when a text changed, 2 on error
    python tools/law_check.py --update   writes the current versions into law_versions.json
"""

import hashlib
import json
import pathlib
import re
import sys
import urllib.request

VERSIONS = (
	pathlib.Path(__file__).resolve().parent.parent / "malta_compliance" / "assets" / "law_versions.json"
)
BASE = "https://legislation.mt"
USER_AGENT = "malta-compliance-law-check (https://github.com/HerrMalta/malta_compliance)"
TEXTS = {
	"eli/cap/123": "Income Tax Act, Cap. 123",
	"eli/sl/123.1": "Deduction for Wear and Tear of Plant and Machinery Rules, S.L. 123.01",
	"eli/sl/123.7": "Income Tax (Deductions) Rules, S.L. 123.07",
	"eli/sl/123.173": "Industrial Buildings and Structures (Capital Allowances) Rules, S.L. 123.173",
	"eli/sl/123.88": "Finance Leasing Rules, S.L. 123.88",
	"eli/cap/372": "Income Tax Management Act, Cap. 372",
	"eli/cap/318": "Social Security Act, Cap. 318",
	"eli/sl/372.16": "Income Tax (Statutory Dates) Rules, S.L. 372.16",
	"eli/sl/372.18": "Payment of Provisional Tax (P.T.) Rules, S.L. 372.18",
	"eli/sl/372.28": "Income Tax (Rate of Interest) Rules, S.L. 372.28",
	"eli/cap/406": "Value Added Tax Act, Cap. 406",
	"eli/sl/406.2": "Value Added Tax (Tax Period) Regulations, S.L. 406.02",
	"eli/sl/406.9": "Value Added Tax (Forms) Regulations, S.L. 406.09",
	"eli/sl/406.14": "Value Added Tax (Recapitulative Statement) Regulations, S.L. 406.14",
	"eli/sl/406.19": "Value Added Tax (Rate of Interest) Regulations, S.L. 406.19",
	"eli/const": "Constitution of Malta",
	"eli/ln/2009/133": "Value Added Tax (Third Schedule) (Amendment) Regulations, 2009, L.N. 133 of 2009",
	"eli/ln/2010/533": "Value Added Tax Act (Amendment of Third Schedule) Regulations, 2010, L.N. 533 of 2010",
	"eli/ln/2018/297": "Value Added Tax Act (Amendment of Third Schedule) Regulations, 2018, L.N. 297 of 2018",
	"eli/ln/2019/250": "Value Added Tax Act (Amendment of Third Schedule) Regulations, 2019, L.N. 250 of 2019",
	"eli/ln/2020/220": "Value Added Tax Act (Amendment of Third Schedule) Regulations, 2020, L.N. 220 of 2020",
	"eli/ln/2024/344": "Value Added Tax Act (Amendment of Third Schedule) Regulations, 2024, L.N. 344 of 2024",
	"eli/act/2025/9": "Budget Measures Implementation Act, 2025, Act IX of 2025",
}
# Version of an amending instrument, whose ELI path names no consolidation date.
PUBLISHED = "published"


def fetch(url: str) -> bytes:
	request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
	with urllib.request.urlopen(request, timeout=120) as response:
		return response.read()


def current(eli: str) -> dict:
	"""Version date of the current consolidation, or PUBLISHED, and the PDF checksum."""
	page = fetch(f"{BASE}/{eli}/eng").decode("utf-8", "replace")
	version = re.search(rf'about="mlt:{re.escape(eli)}/(\d{{8}})/eng"', page)
	published = re.search(rf'about="mlt:{re.escape(eli)}/eng"', page)
	pdf = re.search(r"getpdf/[0-9a-f]+", page)
	if not (version or published) or not pdf:
		raise RuntimeError(f"{eli}: version or PDF link not found on {BASE}/{eli}/eng")
	return {
		"version": version.group(1) if version else PUBLISHED,
		"sha256": hashlib.sha256(fetch(f"{BASE}/{pdf.group(0)}")).hexdigest(),
	}


def main() -> int:
	found = {eli: current(eli) for eli in TEXTS}
	if "--update" in sys.argv:
		VERSIONS.write_text(
			json.dumps(found, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
		)
		return 0
	recorded = json.loads(VERSIONS.read_text(encoding="utf-8"))
	changed = [eli for eli in TEXTS if recorded.get(eli) != found[eli]]
	if not changed:
		return 0
	print(
		"The following consolidated texts on legislation.mt differ from `malta_compliance/assets/law_versions.json`:\n"
	)
	for eli in changed:
		before, after = recorded.get(eli, {}), found[eli]
		print(
			f"- {TEXTS[eli]} ({BASE}/{eli}/eng): version {before.get('version')} -> {after['version']}, "
			f"PDF {str(before.get('sha256'))[:12]} -> {after['sha256'][:12]}"
		)
	print(
		"\nReview the change against docs/capital-allowances.md, docs/income-tax.md, docs/vat.md, "
		"docs/vat-articles-11-12.md, docs/oss.md, docs/place-of-supply.md, docs/recapitulative-statement.md and the "
		"rule registers, then record the new versions with "
		"`python tools/law_check.py --update`."
	)
	return 1


if __name__ == "__main__":
	try:
		sys.exit(main())
	except Exception as e:  # exit code 2 keeps a fetch error apart from a changed text
		print(f"law check failed: {e}", file=sys.stderr)
		sys.exit(2)
