# Copyright (c) 2026 8848 Digital LLP. All rights reserved.
# Proprietary and confidential. Unauthorized copying, distribution, or use
# of this file, via any medium, is strictly prohibited without prior
# written permission from 8848 Digital LLP.
import frappe

from approval_engine.approval_core.generator import amount_field_for

LOG_TABLE = "`tabDocument Workflow Log`"


def execute():
	"""
	Fill the new round/amount/company/department columns on existing workflow log rows.

	Rows written before rounds existed are round 1 (a rejected document could not be resubmitted
	then). Amount/company/department are copied from the document as it is now, the closest record
	available for old rows. The Finance dashboard reads these columns, so they must not be empty.

	Returns:
		None
	"""
	frappe.db.sql(f"UPDATE {LOG_TABLE} SET approval_round = 1 WHERE IFNULL(approval_round, 0) = 0")
	for document_type in frappe.db.sql_list(f"SELECT DISTINCT reference_doctype FROM {LOG_TABLE}"):
		__backfill_snapshot(document_type)


def __backfill_snapshot(document_type):
	"""
	Copy amount/company/department from each logged document of one DocType onto its log rows.

	Parameters:
		document_type (str, required): A DocType that has workflow log rows.

	Returns:
		None
	"""
	if not frappe.db.exists("DocType", document_type):
		return
	meta = frappe.get_meta(document_type)
	amount_field = amount_field_for(document_type)
	if not meta.has_field(amount_field) or not meta.has_field("company"):
		return

	department = ", l.department = p.department" if meta.has_field("department") else ""
	frappe.db.sql(
		f"""
		UPDATE {LOG_TABLE} l
		INNER JOIN `tab{document_type}` p ON p.name = l.reference_name
		SET l.amount = p.`{amount_field}`, l.company = p.company{department}
		WHERE l.reference_doctype = %s AND l.company IS NULL
		""",
		document_type,
	)
