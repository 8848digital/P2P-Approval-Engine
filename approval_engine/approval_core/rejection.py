# Copyright (c) 2026 8848 Digital LLP. All rights reserved.
# Proprietary and confidential. Unauthorized copying, distribution, or use
# of this file, via any medium, is strictly prohibited without prior
# written permission from 8848 Digital LLP.
"""A rejection hands the same document back to its creator (DECISIONS #2, revised 2026-12).

`Rejected` is a draft state. The creator edits the document and uses the `Resubmit` action,
which starts a new approval round at Approver 1. This module holds the rules around that:

- `guard_rejected_edit`: only the creator (or a System Manager) may change a rejected document,
  and its company stays fixed so a resubmit can't hop to another company's approvers.
- `next_round`: the approval-round number written on each `Document Workflow Log` row.
- `queue_rejection_email`: queue the creator's "why it came back" email
  (sent by `email_action/rejection_notice.py`).
- `previous_rejection`: the last rejection before the current round and what the creator
  changed since, shown to the next round's approvers (sidebar and action email).
"""

import json

import frappe
from frappe import _
from frappe.utils import cint, get_fullname

from approval_engine.approval_core.generator import FIRST_STATE, REJECTED_STATE

LOG_DOCTYPE = "Document Workflow Log"
EDIT_OVERRIDE_ROLE = "System Manager"

# Fields every transition touches; they say nothing about what the creator edited.
IGNORED_CHANGE_FIELDS = ("workflow_state", "modified", "modified_by")

# Version `data` keys that hold child-table edits as [table_fieldname, ...] rows.
TABLE_CHANGE_KEYS = ("added", "removed", "row_changed")


def guard_rejected_edit(doc):
    """
    Refuse a save of a rejected document by anyone but its creator, or one that changes company.

    Applies only while the stored state is `Rejected` and the document is a draft. That covers
    the creator's edits and the `Resubmit` save itself. A legacy rejected document (submitted
    under the old flow) is left to Frappe's own submitted-document rules.

    Parameters:
        doc (Document, required): The governed document being saved.

    Returns:
        None
    """
    before = doc.get_doc_before_save()
    if not before or before.get("workflow_state") != REJECTED_STATE or before.docstatus != 0:
        return

    if not __may_edit_rejected(doc):
        frappe.throw(
            _("{0} {1} was rejected and returned to its creator. Only {2} can change or resubmit it.")
            .format(_(doc.doctype), doc.name, get_fullname(doc.owner)),
            frappe.PermissionError,
        )
    if doc.get("company") != before.get("company"):
        frappe.throw(_("Company cannot be changed on a rejected document. "
                       "Create a new document for the other company instead."))


def next_round(last_round, old_state, new_state):
    """
    Approval round for a new log row: the previous row's round, plus one on a resubmit.

    Example: a document rejected in round 1 and resubmitted logs `Rejected -> Pending` as round 2;
    every later row stays round 2 until the next resubmit.

    Parameters:
        last_round (int, optional): Round on the document's latest log row (None/0 when unset).
        old_state (str, optional): State the document is leaving.
        new_state (str, required): State the document is entering.

    Returns:
        int: The round, 1 or higher.
    """
    round_no = cint(last_round) or 1
    if old_state == REJECTED_STATE and new_state == FIRST_STATE:
        return round_no + 1
    return round_no


def queue_rejection_email(doc):
    """
    Queue the "your document was rejected" email to the creator, after the transaction commits.

    A rolled-back rejection therefore never emails anyone.

    Parameters:
        doc (Document, required): The governed document that just entered `Rejected`.

    Returns:
        None
    """
    frappe.enqueue(
        "approval_engine.approval_core.tasks.send_rejection_email",
        queue="short",
        enqueue_after_commit=True,
        doctype=doc.doctype,
        name=doc.name,
    )


def latest_rejection(doctype, name, before_round=None):
    """
    The document's most recent rejection log row, optionally only from earlier rounds.

    Parameters:
        doctype (str, required): Target document's DocType.
        name (str, required): Target document's name.
        before_round (int, optional): Only consider rows from rounds below this one.

    Returns:
        frappe._dict | None: {user, remarks, creation, approval_round}, or None.
    """
    filters = {"reference_doctype": doctype, "reference_name": name,
               "workflow_state": REJECTED_STATE}
    if before_round:
        filters["approval_round"] = ("<", before_round)
    rows = frappe.get_all(
        LOG_DOCTYPE, filters=filters,
        fields=["user", "remarks", "creation", "approval_round"],
        order_by="creation desc", limit=1,
    )
    return rows[0] if rows else None


def current_round(doctype, name):
    """
    The document's current approval round, read from its latest log row.

    Parameters:
        doctype (str, required): Target document's DocType.
        name (str, required): Target document's name.

    Returns:
        int: The round; 1 when nothing has been logged yet.
    """
    rows = frappe.get_all(
        LOG_DOCTYPE, filters={"reference_doctype": doctype, "reference_name": name},
        pluck="approval_round", order_by="creation desc", limit=1,
    )
    return (cint(rows[0]) if rows else 0) or 1


def previous_rejection(doctype, name, round_no):
    """
    The rejection that ended the previous round, and the fields the creator changed since.

    Parameters:
        doctype (str, required): Target document's DocType.
        name (str, required): Target document's name.
        round_no (int, required): The document's current approval round.

    Returns:
        dict | None: {user, full_name, time, remarks, round, changed_fields}; None in round 1.
    """
    if cint(round_no) <= 1:
        return None
    row = latest_rejection(doctype, name, before_round=round_no)
    if not row:
        return None
    return {
        "user": row.user,
        "full_name": get_fullname(row.user),
        "time": str(row.creation),
        "remarks": row.remarks,
        "round": cint(row.approval_round) or 1,
        "changed_fields": changed_fields_since(doctype, name, row.creation),
    }


def changed_fields_since(doctype, name, since):
    """
    Labels of the fields (and child tables) edited after `since`, from Frappe's Version log.

    Parameters:
        doctype (str, required): Target document's DocType.
        name (str, required): Target document's name.
        since (datetime | str, required): Only versions created after this moment count.

    Returns:
        list[str] | None: Translated field labels, in first-changed order, without duplicates;
        None when the DocType has "Track Changes" off, so "unknown" isn't shown as "nothing".
    """
    meta = frappe.get_meta(doctype)
    if not meta.track_changes:
        return None

    versions = frappe.get_all(
        "Version",
        filters={"ref_doctype": doctype, "docname": name, "creation": (">", since)},
        pluck="data", order_by="creation asc",
    )
    fieldnames = []
    for data in versions:
        fieldnames += __fields_in_version(data)

    distinct = dict.fromkeys(f for f in fieldnames if f not in IGNORED_CHANGE_FIELDS)
    return [_(meta.get_label(fieldname)) for fieldname in distinct]


def __may_edit_rejected(doc):
    """
    Whether the session user may change a rejected document: its creator or a System Manager.

    Parameters:
        doc (Document, required): The rejected document.

    Returns:
        bool: True when allowed.
    """
    user = frappe.session.user
    return user == doc.owner or EDIT_OVERRIDE_ROLE in frappe.get_roles(user)


def __fields_in_version(data):
    """
    Field names one Version entry touched: plain fields plus the child tables edited.

    Parameters:
        data (str, required): The Version's JSON `data`.

    Returns:
        list[str]: Field names, possibly with duplicates.
    """
    try:
        diff = json.loads(data or "{}")
    except ValueError:
        return []
    fields = [change[0] for change in diff.get("changed") or []]
    for key in TABLE_CHANGE_KEYS:
        fields += __table_fields(diff, key)
    return fields


def __table_fields(diff, key):
    """
    Child-table field names listed under one Version diff key.

    Parameters:
        diff (dict, required): Parsed Version data.
        key (str, required): One of TABLE_CHANGE_KEYS.

    Returns:
        list[str]: Table field names.
    """
    return [row[0] for row in diff.get(key) or [] if row]
