# Copyright (c) 2026 8848 Digital LLP. All rights reserved.
# Proprietary and confidential. Unauthorized copying, distribution, or use
# of this file, via any medium, is strictly prohibited without prior
# written permission from 8848 Digital LLP.

"""Pure-logic tests for "a rejection returns the document to its creator".

Covers the workflow shape (draft `Rejected` + creator-only `Resubmit`), round numbering, the
edit guard, the rejection email routing, the sidebar's round split, the dashboard reading
amounts from the log, and the write-once log. Database calls are mocked; the full
reject -> edit -> resubmit -> approve flow is exercised end-to-end on a site separately.
"""

import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import frappe
from frappe.tests import UnitTestCase

from approval_engine.approval_core import activity, generator, rejection, remarks, runtime
from approval_engine.approval_core.dashboard import finance_dashboard as fd
from approval_engine.approval_core.doctype.document_workflow_log import document_workflow_log_utils
from approval_engine.approval_core.email_action import rejection_notice

CREATOR = "creator@example.com"
APPROVER = "approver@example.com"


class UnitTestRejection(UnitTestCase):
    """No-database tests for the rejection-returns-to-creator flow."""

    # -- workflow shape -------------------------------------------------------

    def test_rejected_is_a_draft_state(self):
        """A rejected document stays a draft, so it never posts to the ledger."""
        self.assertEqual(generator.STATE_DOCSTATUS["Rejected"], "0")

    def test_resubmit_is_creator_only_and_restarts_at_pending(self):
        """Resubmit goes Rejected -> Pending, only for the owner of a draft."""
        row = generator._resubmit_transition()
        self.assertEqual((row["state"], row["action"], row["next_state"]),
                         ("Rejected", "Resubmit", "Pending"))
        self.assertIn("doc.owner == frappe.session.user", row["condition"])
        self.assertIn("doc.docstatus == 0", row["condition"])
        self.assertIn("Resubmit", generator.ACTIONS)

    def test_resubmit_remarks_match_their_action(self):
        """Remarks stashed for Resubmit attach to the move into Pending."""
        self.assertEqual(remarks.action_for_state("Pending"), "Resubmit")
        self.assertEqual(remarks.action_for_state("Rejected"), "Reject")

    # -- rounds ---------------------------------------------------------------

    def test_round_starts_at_one(self):
        """Without a logged round (new doc or legacy row) the round is 1."""
        self.assertEqual(rejection.next_round(None, None, "Approved 1"), 1)
        self.assertEqual(rejection.next_round(0, "Pending", "Approved 1"), 1)

    def test_round_bumps_only_on_resubmit(self):
        """Only Rejected -> Pending opens a new round; other moves keep it."""
        self.assertEqual(rejection.next_round(1, "Rejected", "Pending"), 2)
        self.assertEqual(rejection.next_round(2, "Pending", "Rejected"), 2)
        self.assertEqual(rejection.next_round(2, "Approved 1", "Approved"), 2)

    # -- edit guard -----------------------------------------------------------

    def _rejected_doc(self, company="C1", owner=CREATOR, before_state="Rejected", docstatus=0):
        """
        A document being saved whose stored version sits in `before_state`.

        Parameters:
            company (str, optional): Company on the incoming save.
            owner (str, optional): Document owner.
            before_state (str, optional): Stored workflow state.
            docstatus (int, optional): Stored docstatus.

        Returns:
            MagicMock: A document stand-in.
        """
        before = SimpleNamespace(docstatus=docstatus)
        before.get = {"workflow_state": before_state, "company": "C1"}.get
        doc = MagicMock(doctype="BRN", owner=owner, docstatus=docstatus)
        doc.name = "BRN-0001"
        doc.get_doc_before_save.return_value = before
        doc.get.side_effect = {"company": company}.get
        return doc

    def _guard(self, doc, user, roles=()):
        """
        Run the edit guard as `user` holding `roles`.

        Parameters:
            doc (MagicMock, required): Document stand-in.
            user (str, required): Session user.
            roles (tuple, optional): Roles that user holds.

        Returns:
            None
        """
        with patch.object(rejection.frappe, "session", SimpleNamespace(user=user)), \
             patch.object(rejection.frappe, "get_roles", return_value=list(roles)), \
             patch.object(rejection, "get_fullname", return_value="Creator"):
            rejection.guard_rejected_edit(doc)

    def test_creator_may_edit_rejected_doc(self):
        """The creator's own edit of a rejected document goes through."""
        self._guard(self._rejected_doc(), CREATOR)

    def test_other_user_may_not_edit_rejected_doc(self):
        """Anyone else (without System Manager) is refused."""
        with self.assertRaises(frappe.PermissionError):
            self._guard(self._rejected_doc(), APPROVER)

    def test_system_manager_may_edit_rejected_doc(self):
        """A System Manager can still correct a rejected document."""
        self._guard(self._rejected_doc(), APPROVER, roles=("System Manager",))

    def test_company_change_refused(self):
        """A rejected document can't move to another company's approvers."""
        with self.assertRaises(frappe.ValidationError):
            self._guard(self._rejected_doc(company="C2"), CREATOR)

    def test_guard_ignores_other_states_and_legacy_submitted(self):
        """Only a draft sitting in Rejected is guarded."""
        self._guard(self._rejected_doc(before_state="Approved 1"), APPROVER)
        self._guard(self._rejected_doc(docstatus=1), APPROVER)

    # -- rejection email ------------------------------------------------------

    def test_rejected_queues_creator_email_not_approver_email(self):
        """Entering Rejected emails the creator and never the approver chain."""
        doc = MagicMock(doctype="BRN", workflow_state="Rejected")
        doc.name = "BRN-0001"
        doc.has_value_changed.return_value = True
        with patch.object(runtime, "_managed", return_value=True), \
             patch.object(runtime, "supersede_links"), \
             patch.object(runtime, "_sync_additional_reviewer"), \
             patch.object(runtime, "queue_rejection_email") as queue, \
             patch.object(runtime.frappe, "enqueue") as enqueue:
            runtime.target_on_update(doc)
        queue.assert_called_once_with(doc)
        enqueue.assert_not_called()

    def test_system_owner_is_not_emailed(self):
        """Administrator/Guest-owned documents get no rejection email."""
        doc = MagicMock(doctype="BRN", owner="Administrator")
        doc.name = "BRN-0001"
        row = frappe._dict(user=APPROVER, remarks="Wrong rate", approval_round=1)
        with patch.object(rejection_notice, "latest_rejection", return_value=row), \
             patch.object(rejection_notice.frappe, "sendmail") as sendmail:
            self.assertEqual(rejection_notice.send_rejection_email(doc), 0)
        sendmail.assert_not_called()

    # -- changed fields -------------------------------------------------------

    def test_changed_fields_lists_fields_and_tables_once(self):
        """Version diffs become distinct labels; transition-only fields are dropped."""
        versions = [
            json.dumps({"changed": [["grand_total", 1, 2], ["workflow_state", "Rejected", "Pending"]]}),
            json.dumps({"row_changed": [["items", 0, "row1", []]], "changed": [["grand_total", 2, 3]]}),
        ]
        meta = MagicMock(track_changes=1)
        meta.get_label.side_effect = {"grand_total": "Grand Total", "items": "Items"}.get
        with patch.object(rejection.frappe, "get_meta", return_value=meta), \
             patch.object(rejection.frappe, "get_all", return_value=versions):
            self.assertEqual(rejection.changed_fields_since("PO", "PO-1", "2026-01-01"),
                             ["Grand Total", "Items"])

    def test_changed_fields_unknown_when_untracked(self):
        """With Track Changes off the answer is None (unknown), not an empty list."""
        with patch.object(rejection.frappe, "get_meta", return_value=MagicMock(track_changes=0)):
            self.assertIsNone(rejection.changed_fields_since("BRN", "BRN-1", "2026-01-01"))

    # -- sidebar rounds -------------------------------------------------------

    def test_sidebar_keeps_only_the_current_round(self):
        """Round-1 actions don't leak into round 2's chain; the round starts at the resubmit."""
        logs = [
            frappe._dict(workflow_state="Approved 1", approval_round=None, creation="t1"),
            frappe._dict(workflow_state="Rejected", approval_round=1, creation="t2"),
            frappe._dict(workflow_state="Pending", approval_round=2, creation="t3"),
        ]
        round_no, round_logs, start = activity._current_round(logs)
        self.assertEqual(round_no, 2)
        self.assertEqual([log.workflow_state for log in round_logs], ["Pending"])
        self.assertEqual(start, "t3")

    def test_sidebar_round_one_has_no_start(self):
        """In round 1 every row counts and reviewers aren't filtered by time."""
        logs = [frappe._dict(workflow_state="Approved 1", approval_round=1, creation="t1")]
        self.assertEqual(activity._current_round(logs), (1, logs, None))

    # -- dashboard ------------------------------------------------------------

    def test_acted_reads_amount_and_company_from_log(self):
        """Approved/rejected totals use the log's frozen amount and company."""
        with patch.object(fd, "amount_field_for", return_value="total_amount"), \
             patch.object(frappe.db, "sql", return_value=[]) as sql:
            fd.rejected_for_doctype("BRN", "C1", APPROVER)
        query = sql.call_args.args[0]
        self.assertIn("l.amount AS amount", query)
        self.assertIn("l.company          = %(company)s", query)
        self.assertNotIn("p.`total_amount`", query)

    def test_acted_counts_a_document_once_with_latest_amount(self):
        """Approved in two rounds -> one record, at the later round's amount."""
        rows = [frappe._dict(name="BRN-1", amount=100), frappe._dict(name="BRN-1", amount=70)]
        with patch.object(fd, "amount_field_for", return_value="total_amount"), \
             patch.object(frappe.db, "sql", return_value=rows):
            result = fd.approved_for_doctype("BRN", "C1", APPROVER)
        self.assertEqual((result["records"], result["amount"]), (1, 70.0))

    def test_returned_lists_creators_rejected_drafts(self):
        """Returned-to-me = the user's own drafts sitting in Rejected."""
        with patch.object(fd, "amount_field_for", return_value="total_amount"), \
             patch.object(frappe.db, "sql", return_value=[]) as sql:
            fd.returned_for_doctype("BRN", "C1", CREATOR)
        query, params = sql.call_args.args[0], sql.call_args.args[1]
        self.assertIn("p.owner          = %(user)s", query)
        self.assertIn("p.docstatus      = 0", query)
        self.assertEqual((params["user"], params["rejected"]), (CREATOR, "Rejected"))

    # -- write-once log -------------------------------------------------------

    def test_log_change_refused_outside_maintenance(self):
        """Editing or deleting a log row is refused in normal operation."""
        with patch.object(document_workflow_log_utils.frappe, "flags", frappe._dict()):
            with self.assertRaises(frappe.PermissionError):
                document_workflow_log_utils.refuse_change("edited")

    def test_log_change_allowed_during_migrate(self):
        """Migrations (patches) may still maintain log rows."""
        with patch.object(document_workflow_log_utils.frappe, "flags", frappe._dict(in_migrate=True)):
            document_workflow_log_utils.refuse_change("edited")
