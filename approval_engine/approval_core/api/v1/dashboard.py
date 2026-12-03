# Copyright (c) 2026 8848 Digital LLP. All rights reserved.
# Proprietary and confidential. Unauthorized copying, distribution, or use
# of this file, via any medium, is strictly prohibited without prior
# written permission from 8848 Digital LLP.
"""Whitelisted endpoints for the Finance Overview dashboard.

Thin wrappers over the per-DocType aggregation logic in
``approval_core.dashboard.finance_dashboard``. Each returns the standard
response envelope; the heavy query logic lives in the dashboard data provider,
not here.
"""

import frappe

from approval_engine.approval_core.dashboard import finance_dashboard as fd
from approval_engine.utils.api_handlers.response_formatter import api_response


def _resolve_user(user):
    """Resolve the effective user for a summary request.

    A caller may only request another user's summary if they are a System
    Manager; otherwise the request is scoped to the session user.

    Parameters:
        user (str, optional): Requested user. Defaults to the session user.

    Returns:
        str: The user the summary should be built for.
    """
    if user and user != frappe.session.user:
        frappe.only_for("System Manager")
    return user or frappe.session.user


@frappe.whitelist()
def get_pending_summary(company, user=None):
    """Per-DocType count + amount of documents pending on a user in a company.

    Path: approval_engine.approval_core.api.v1.dashboard.get_pending_summary
    Method: GET

    Parameters:
        company (str, required): Company to scope the summary to.
        user (str, optional): User to build the summary for; defaults to the
            session user. Only a System Manager may request another user.

    Returns:
        dict: Envelope whose ``data`` maps each target DocType to
        ``{records, amount, names}``.
    """
    return api_response(
        data=fd.pending_summary(company, _resolve_user(user)),
        message="Pending summary fetched successfully",
    )


@frappe.whitelist()
def get_on_hold_summary(company, user=None):
    """Per-DocType count + amount of documents on hold by a user in a company.

    Path: approval_engine.approval_core.api.v1.dashboard.get_on_hold_summary
    Method: GET

    Parameters:
        company (str, required): Company to scope the summary to.
        user (str, optional): User to build the summary for; defaults to the
            session user. Only a System Manager may request another user.

    Returns:
        dict: Envelope whose ``data`` maps each target DocType to
        ``{records, amount, names}``.
    """
    return api_response(
        data=fd.on_hold_summary(company, _resolve_user(user)),
        message="On-hold summary fetched successfully",
    )


@frappe.whitelist()
def get_approved_summary(company, from_date=None, to_date=None, user=None):
    """Per-DocType count + amount of documents a user approved in a date range.

    Path: approval_engine.approval_core.api.v1.dashboard.get_approved_summary
    Method: GET

    Parameters:
        company (str, required): Company to scope the summary to.
        from_date (str, optional): Inclusive start date (YYYY-MM-DD).
        to_date (str, optional): Inclusive end date (YYYY-MM-DD).
        user (str, optional): User to build the summary for; defaults to the
            session user. Only a System Manager may request another user.

    Returns:
        dict: Envelope whose ``data`` maps each target DocType to
        ``{records, amount, names}``.
    """
    return api_response(
        data=fd.approved_summary(company, _resolve_user(user), from_date, to_date),
        message="Approved summary fetched successfully",
    )


@frappe.whitelist()
def get_rejected_summary(company, from_date=None, to_date=None, user=None):
    """Per-DocType count + amount of documents a user rejected in a date range.

    Path: approval_engine.approval_core.api.v1.dashboard.get_rejected_summary
    Method: GET

    Parameters:
        company (str, required): Company to scope the summary to.
        from_date (str, optional): Inclusive start date (YYYY-MM-DD).
        to_date (str, optional): Inclusive end date (YYYY-MM-DD).
        user (str, optional): User to build the summary for; defaults to the
            session user. Only a System Manager may request another user.

    Returns:
        dict: Envelope whose ``data`` maps each target DocType to
        ``{records, amount, names}``.
    """
    return api_response(
        data=fd.rejected_summary(company, _resolve_user(user), from_date, to_date),
        message="Rejected summary fetched successfully",
    )


@frappe.whitelist()
def get_detail_summary(company, from_date=None, to_date=None, user=None):
    """Per-DocType {approved, rejected} summary for a user over a date range.

    The single call the dashboard's Detailed view needs — both rows per DocType
    column in one round trip.

    Path: approval_engine.approval_core.api.v1.dashboard.get_detail_summary
    Method: GET

    Parameters:
        company (str, required): Company to scope the summary to.
        from_date (str, optional): Inclusive start date (YYYY-MM-DD).
        to_date (str, optional): Inclusive end date (YYYY-MM-DD).
        user (str, optional): User to build the summary for; defaults to the
            session user. Only a System Manager may request another user.

    Returns:
        dict: Envelope whose ``data`` maps each target DocType to
        ``{approved, rejected}``, each ``{records, amount, names}``.
    """
    return api_response(
        data=fd.detail_summary(company, _resolve_user(user), from_date, to_date),
        message="Detail summary fetched successfully",
    )


@frappe.whitelist()
def get_dashboard_summary(company, user=None):
    """Per-DocType {pending, on_hold, returned} summary for a user in a company.

    The single call the dashboard needs — every overview row per DocType column
    in one round trip. ``returned`` is the user's own documents rejected back to
    them, waiting to be edited and resubmitted.

    Path: approval_engine.approval_core.api.v1.dashboard.get_dashboard_summary
    Method: GET

    Parameters:
        company (str, required): Company to scope the summary to.
        user (str, optional): User to build the summary for; defaults to the
            session user. Only a System Manager may request another user.

    Returns:
        dict: Envelope whose ``data`` maps each target DocType to
        ``{pending, on_hold, returned}``, each ``{records, amount, names}``.
    """
    return api_response(
        data=fd.dashboard_summary(company, _resolve_user(user)),
        message="Dashboard summary fetched successfully",
    )
