# Copyright (c) 2026 8848 Digital LLP. All rights reserved.
# Proprietary and confidential. Unauthorized copying, distribution, or use
# of this file, via any medium, is strictly prohibited without prior
# written permission from 8848 Digital LLP.

import frappe
from frappe.model.document import Document

from approval_engine.approval_core.doctype.document_workflow_log.document_workflow_log_utils import (
    add_lookup_index,
    refuse_change,
)


class DocumentWorkflowLog(Document):
	"""Audit record of one workflow state change: who moved the document, from where to where, and why.

	Write-once: a rejected document no longer leaves a cancelled copy behind, so this log is the
	only record of the rejection and must not be edited or deleted after it is written.
	"""

	def validate(self):
		"""
		Refuse edits to an existing log row.

		Returns:
			None
		"""
		if not self.is_new():
			refuse_change(frappe._("edited"))

	def on_trash(self):
		"""
		Refuse deleting a log row.

		Returns:
			None
		"""
		refuse_change(frappe._("deleted"))


def on_doctype_update():
	"""
	Frappe hook run on migrate: add the composite index the dashboard and sidebar queries use.

	Returns:
		None
	"""
	add_lookup_index()
