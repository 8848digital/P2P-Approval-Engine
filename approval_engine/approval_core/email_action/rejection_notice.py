# Copyright (c) 2026 8848 Digital LLP. All rights reserved.
# Proprietary and confidential. Unauthorized copying, distribution, or use
# of this file, via any medium, is strictly prohibited without prior
# written permission from 8848 Digital LLP.
"""Email a document's creator that an approver rejected it, why, and how to resubmit.

Runs in a background job after the rejection commits (`tasks.send_rejection_email`). The
document is back with its creator as an editable draft (see `rejection.py`).
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, fmt_money, get_fullname, get_url_to_form

from approval_engine.approval_core.generator import amount_field_for
from approval_engine.approval_core.rejection import latest_rejection

REJECTION_EMAIL_TEMPLATE = "approval_rejected"

# System users that own documents (imports, setup) but read no mail.
NO_NOTICE_USERS = ("Administrator", "Guest")


def send_rejection_email(doc):
    """
    Email the creator who rejected the document, why, and how to resubmit it.

    Skipped (and logged) when the creator is a system user, disabled, or has no email.

    Parameters:
        doc (Document, required): The governed document, currently in `Rejected`.

    Returns:
        int: 1 when an email was queued, else 0.
    """
    email = __notice_email(doc.owner)
    rejection = latest_rejection(doc.doctype, doc.name)
    if not email or not rejection:
        reason = "no rejection logged" if email else f"owner {doc.owner} has no usable email"
        frappe.logger("approval_engine").info(
            f"Rejection email skipped for {doc.doctype} {doc.name}: {reason}")
        return 0

    frappe.sendmail(
        recipients=[email],
        subject=_("Rejected: {0} {1}").format(_(doc.doctype), doc.name),
        template=REJECTION_EMAIL_TEMPLATE,
        args=__email_args(doc, rejection),
        reference_doctype=doc.doctype,
        reference_name=doc.name,
    )
    return 1


def __notice_email(user):
    """
    Email address to notify `user` at, or None for system/disabled users.

    Parameters:
        user (str, required): The document's owner.

    Returns:
        str | None: The address, or None when the user can't be emailed.
    """
    if not user or user in NO_NOTICE_USERS:
        return None
    return frappe.db.get_value("User", {"name": user, "enabled": 1}, "email")


def __email_args(doc, rejection):
    """
    Template arguments for the rejection email.

    Parameters:
        doc (Document, required): The rejected document.
        rejection (frappe._dict, required): Its latest rejection log row.

    Returns:
        dict: Arguments for `templates/emails/approval_rejected.html`.
    """
    amount = flt(doc.get(amount_field_for(doc.doctype)))
    return {
        "creator_name": get_fullname(doc.owner),
        "doctype": _(doc.doctype),
        "docname": doc.name,
        "company": doc.get("company"),
        "department": doc.get("department"),
        "amount": fmt_money(amount, currency=doc.get("currency")),
        "rejected_by": get_fullname(rejection.user),
        "reason": rejection.remarks,
        "round": cint(rejection.approval_round) or 1,
        "form_url": get_url_to_form(doc.doctype, doc.name),
    }
