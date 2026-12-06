"""The recapitulative statement (docs/recapitulative-statement.md): the Sales Invoice field "Triangular Trade". The
record "Malta Recapitulative Entry" and the report "Recapitulative Statement Malta" are synced with the app's
DocTypes and reports.
"""

from malta_compliance.setup import vat


def execute():
	vat.ensure_custom_fields()
