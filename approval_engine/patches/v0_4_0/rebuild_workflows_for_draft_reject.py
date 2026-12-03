# Copyright (c) 2026 8848 Digital LLP. All rights reserved.
# Proprietary and confidential. Unauthorized copying, distribution, or use
# of this file, via any medium, is strictly prohibited without prior
# written permission from 8848 Digital LLP.
import frappe

from approval_engine.approval_core.generator import build_workflow, ensure_actions, workflow_name


def execute():
	"""
	Rebuild every active engine workflow so `Rejected` is a draft state with a `Resubmit` path.

	Workflows are only regenerated when a matrix is submitted, so existing sites would keep the
	old submitted `Rejected` state until then. Only our own active workflows are touched; a
	workflow someone else built for the DocType is left alone. Documents already rejected under
	the old flow stay submitted and are cancelled and amended as before.

	Returns:
		None
	"""
	ensure_actions()
	document_types = frappe.get_all(
		"Approval Matrix", filters={"docstatus": 1}, distinct=True, pluck="document_type")
	for document_type in document_types:
		if frappe.db.get_value("Workflow", workflow_name(document_type), "is_active"):
			build_workflow(document_type)
