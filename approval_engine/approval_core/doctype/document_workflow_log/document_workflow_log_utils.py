# Copyright (c) 2026 8848 Digital LLP. All rights reserved.
# Proprietary and confidential. Unauthorized copying, distribution, or use
# of this file, via any medium, is strictly prohibited without prior
# written permission from 8848 Digital LLP.
"""Write-once guard and indexing for `Document Workflow Log`."""

import frappe
from frappe import _

DOCTYPE = "Document Workflow Log"

# (reference_doctype, reference_name) narrows to one document; workflow_state + user serve the
# dashboard's "moved into state X by user Y" lookups without a table scan.
LOOKUP_INDEX_FIELDS = ["reference_doctype", "reference_name", "workflow_state", "user"]


def refuse_change(verb):
	"""
	Stop an edit or delete of an audit row, except during migrate/install/uninstall.

	Patches still backfill columns, but they do it with SQL, which never reaches this guard.

	Parameters:
		verb (str, required): Translated past participle for the message ("edited"/"deleted").

	Returns:
		None
	"""
	if __is_maintenance():
		return
	frappe.throw(
		_("Workflow log entries are an audit trail and cannot be {0}.").format(verb),
		frappe.PermissionError,
	)


def add_lookup_index():
	"""
	Create the composite lookup index on the log table (idempotent).

	Returns:
		None
	"""
	frappe.db.add_index(DOCTYPE, LOOKUP_INDEX_FIELDS)


def __is_maintenance():
	"""
	Whether the site is migrating, installing or uninstalling.

	Returns:
		bool: True during those operations.
	"""
	flags = frappe.flags
	return bool(flags.in_migrate or flags.in_install or flags.in_uninstall or flags.in_patch)
