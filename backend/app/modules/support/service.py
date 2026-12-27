"""Service layer for Studio Support Desk tickets & Super Admin queue."""

from __future__ import annotations

import secrets
from typing import Any

from sqlalchemy import func, select

from app.core.audit import write_audit_log
from app.core.exceptions import BusinessRuleError, NotFoundError
from app.db.base import new_uuid, utcnow
from app.db.models import SupportTicket, SupportTicketMessage, Tenant
from app.db.session import control_plane_session
from app.modules.support.schemas import (
    AdminTicketUpdateRequest,
    OwnerTicketStatusRequest,
    TicketCreateRequest,
    TicketMessageCreateRequest,
)


def _generate_ticket_number() -> str:
    year = utcnow().year
    return f"TKT-{year}-{secrets.token_hex(3).upper()}"


def _serialize_ticket(
    t: SupportTicket,
    *,
    tenant_name: str | None = None,
    messages: list[SupportTicketMessage] | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": t.id,
        "ticketNumber": t.ticket_number,
        "tenantId": t.tenant_id,
        "studioName": tenant_name,
        "createdByUserId": t.created_by_user_id,
        "assignedAdminId": t.assigned_admin_id,
        "subject": t.subject,
        "moduleArea": t.module_area,
        "priority": t.priority,
        "status": t.status,
        "lastReplyAt": t.last_reply_at.isoformat(),
        "lastReplyBy": t.last_reply_by,
        "unreadByAdmin": t.status in {"open", "in_progress"} and t.last_reply_by == "STUDIO_OWNER",
        "unreadByOwner": t.status in {"waiting_owner", "resolved"} and t.last_reply_by == "SUPER_ADMIN",
        "closedAt": t.closed_at.isoformat() if t.closed_at else None,
        "createdAt": t.created_at.isoformat(),
        "updatedAt": t.updated_at.isoformat(),
    }
    if messages is not None:
        out["messages"] = [
            {
                "id": m.id,
                "ticketId": m.ticket_id,
                "senderType": m.sender_type,
                "senderId": m.sender_id,
                "body": m.body,
                "createdAt": m.created_at.isoformat(),
            }
            for m in sorted(messages, key=lambda x: x.created_at)
        ]
    return out


# ------------------------------------------------------------------------------
# Studio Owner Operations (strictly scoped to principal.tenant_id)
# ------------------------------------------------------------------------------


def create_owner_ticket(
    *,
    tenant_id: str,
    user_id: str,
    payload: TicketCreateRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    now = utcnow()
    with control_plane_session(reason="support_owner_create_ticket", auto_commit=True) as s:
        ticket_number = _generate_ticket_number()
        while (
            s.execute(
                select(SupportTicket.id).where(SupportTicket.ticket_number == ticket_number)
            ).scalar_one_or_none()
            is not None
        ):
            ticket_number = _generate_ticket_number()

        ticket = SupportTicket(
            id=new_uuid(),
            ticket_number=ticket_number,
            tenant_id=tenant_id,
            created_by_user_id=user_id,
            subject=payload.subject,
            module_area=payload.module_area,
            priority=payload.priority,
            status="open",
            last_reply_at=now,
            last_reply_by="STUDIO_OWNER",
        )
        s.add(ticket)
        s.flush()

        msg = SupportTicketMessage(
            id=new_uuid(),
            ticket_id=ticket.id,
            tenant_id=tenant_id,
            sender_type="STUDIO_OWNER",
            sender_id=user_id,
            body=payload.message,
            created_at=now,
        )
        s.add(msg)
        s.flush()

        write_audit_log(
            s,
            actor_type="STUDIO_OWNER",
            actor_id=user_id,
            tenant_id=tenant_id,
            action="support.ticket_created",
            resource_type="support_ticket",
            resource_id=ticket.id,
            outcome="SUCCESS",
            after={
                "ticketNumber": ticket.ticket_number,
                "moduleArea": ticket.module_area,
                "priority": ticket.priority,
            },
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return _serialize_ticket(ticket, messages=[msg])


def list_owner_tickets(
    tenant_id: str,
    *,
    status_filter: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    bounded_limit = max(1, min(limit, 100))
    bounded_offset = max(0, offset)

    with control_plane_session(reason="support_owner_list_tickets", auto_commit=False) as s:
        stmt = select(SupportTicket).where(SupportTicket.tenant_id == tenant_id)
        if status_filter and status_filter != "all":
            stmt = stmt.where(SupportTicket.status == status_filter)

        rows = (
            s.execute(
                stmt.order_by(SupportTicket.last_reply_at.desc())
                .limit(bounded_limit)
                .offset(bounded_offset)
            )
            .scalars()
            .all()
        )
        count_rows = s.execute(
            select(SupportTicket.status, func.count())
            .where(SupportTicket.tenant_id == tenant_id)
            .group_by(SupportTicket.status)
        ).all()
        counts = {st: int(cnt) for st, cnt in count_rows}
        open_total = counts.get("open", 0) + counts.get("in_progress", 0) + counts.get("waiting_owner", 0)

        return {
            "items": [_serialize_ticket(r) for r in rows],
            "counts": {
                "open": counts.get("open", 0),
                "inProgress": counts.get("in_progress", 0),
                "waitingOwner": counts.get("waiting_owner", 0),
                "resolved": counts.get("resolved", 0),
                "closed": counts.get("closed", 0),
                "activeTotal": open_total,
                "all": sum(counts.values()),
            },
            "limit": bounded_limit,
            "offset": bounded_offset,
        }


def get_owner_ticket(tenant_id: str, ticket_id: str) -> dict[str, Any]:
    with control_plane_session(reason="support_owner_get_ticket", auto_commit=False) as s:
        ticket = s.execute(
            select(SupportTicket).where(
                SupportTicket.id == ticket_id, SupportTicket.tenant_id == tenant_id
            )
        ).scalar_one_or_none()
        if ticket is None:
            raise NotFoundError("Support ticket not found.")
        msgs = (
            s.execute(
                select(SupportTicketMessage).where(SupportTicketMessage.ticket_id == ticket.id)
            )
            .scalars()
            .all()
        )
        return _serialize_ticket(ticket, messages=msgs)


def reply_owner_ticket(
    *,
    tenant_id: str,
    user_id: str,
    ticket_id: str,
    payload: TicketMessageCreateRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    now = utcnow()
    with control_plane_session(reason="support_owner_reply_ticket", auto_commit=True) as s:
        ticket = s.execute(
            select(SupportTicket)
            .where(SupportTicket.id == ticket_id, SupportTicket.tenant_id == tenant_id)
            .with_for_update()
        ).scalar_one_or_none()
        if ticket is None:
            raise NotFoundError("Support ticket not found.")
        if ticket.status == "closed":
            raise BusinessRuleError("Reopen this ticket before posting a follow-up reply.")

        msg = SupportTicketMessage(
            id=new_uuid(),
            ticket_id=ticket.id,
            tenant_id=tenant_id,
            sender_type="STUDIO_OWNER",
            sender_id=user_id,
            body=payload.body,
            created_at=now,
        )
        s.add(msg)
        ticket.last_reply_at = now
        ticket.last_reply_by = "STUDIO_OWNER"
        if ticket.status in {"waiting_owner", "resolved"}:
            ticket.status = "open"
        s.flush()

        write_audit_log(
            s,
            actor_type="STUDIO_OWNER",
            actor_id=user_id,
            tenant_id=tenant_id,
            action="support.owner_replied",
            resource_type="support_ticket",
            resource_id=ticket.id,
            outcome="SUCCESS",
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        msgs = (
            s.execute(
                select(SupportTicketMessage).where(SupportTicketMessage.ticket_id == ticket.id)
            )
            .scalars()
            .all()
        )
        return _serialize_ticket(ticket, messages=msgs)


def update_owner_ticket_status(
    *,
    tenant_id: str,
    user_id: str,
    ticket_id: str,
    payload: OwnerTicketStatusRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    now = utcnow()
    with control_plane_session(reason="support_owner_update_status", auto_commit=True) as s:
        ticket = s.execute(
            select(SupportTicket)
            .where(SupportTicket.id == ticket_id, SupportTicket.tenant_id == tenant_id)
            .with_for_update()
        ).scalar_one_or_none()
        if ticket is None:
            raise NotFoundError("Support ticket not found.")
        before = {"status": ticket.status}
        ticket.status = payload.status
        ticket.closed_at = now if payload.status == "closed" else None
        s.flush()

        write_audit_log(
            s,
            actor_type="STUDIO_OWNER",
            actor_id=user_id,
            tenant_id=tenant_id,
            action="support.owner_status_changed",
            resource_type="support_ticket",
            resource_id=ticket.id,
            outcome="SUCCESS",
            before=before,
            after={"status": ticket.status},
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        msgs = (
            s.execute(
                select(SupportTicketMessage).where(SupportTicketMessage.ticket_id == ticket.id)
            )
            .scalars()
            .all()
        )
        return _serialize_ticket(ticket, messages=msgs)


# ------------------------------------------------------------------------------
# Super Admin Support Queue Operations (audited, zero customer PII)
# ------------------------------------------------------------------------------


def list_admin_tickets(
    *,
    admin_id: str,
    status_filter: str | None = None,
    priority_filter: str | None = None,
    module_filter: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    bounded_limit = max(1, min(limit, 100))
    bounded_offset = max(0, offset)

    with control_plane_session(reason="support_admin_list_tickets", auto_commit=False) as s:
        stmt = select(SupportTicket, Tenant.name).join(
            Tenant, Tenant.id == SupportTicket.tenant_id
        )
        if status_filter and status_filter != "all":
            stmt = stmt.where(SupportTicket.status == status_filter)
        if priority_filter:
            stmt = stmt.where(SupportTicket.priority == priority_filter)
        if module_filter:
            stmt = stmt.where(SupportTicket.module_area == module_filter)

        rows = s.execute(
            stmt.order_by(SupportTicket.last_reply_at.desc())
            .limit(bounded_limit)
            .offset(bounded_offset)
        ).all()

        count_rows = s.execute(
            select(SupportTicket.status, func.count()).group_by(SupportTicket.status)
        ).all()
        counts = {st: int(cnt) for st, cnt in count_rows}
        unread_admin = int(
            s.execute(
                select(func.count())
                .select_from(SupportTicket)
                .where(
                    SupportTicket.status.in_(["open", "in_progress"]),
                    SupportTicket.last_reply_by == "STUDIO_OWNER",
                )
            ).scalar_one()
        )

        return {
            "items": [_serialize_ticket(t, tenant_name=t_name) for t, t_name in rows],
            "counts": {
                "open": counts.get("open", 0),
                "inProgress": counts.get("in_progress", 0),
                "waitingOwner": counts.get("waiting_owner", 0),
                "resolved": counts.get("resolved", 0),
                "closed": counts.get("closed", 0),
                "unreadByAdmin": unread_admin,
                "activeTotal": counts.get("open", 0)
                + counts.get("in_progress", 0)
                + counts.get("waiting_owner", 0),
                "all": sum(counts.values()),
            },
            "limit": bounded_limit,
            "offset": bounded_offset,
        }


def get_admin_ticket(ticket_id: str) -> dict[str, Any]:
    with control_plane_session(reason="support_admin_get_ticket", auto_commit=False) as s:
        row = s.execute(
            select(SupportTicket, Tenant.name)
            .join(Tenant, Tenant.id == SupportTicket.tenant_id)
            .where(SupportTicket.id == ticket_id)
        ).first()
        if row is None:
            raise NotFoundError("Support ticket not found.")
        ticket, tenant_name = row
        msgs = (
            s.execute(
                select(SupportTicketMessage).where(SupportTicketMessage.ticket_id == ticket.id)
            )
            .scalars()
            .all()
        )
        return _serialize_ticket(ticket, tenant_name=tenant_name, messages=msgs)


def update_admin_ticket(
    *,
    admin_id: str,
    ticket_id: str,
    payload: AdminTicketUpdateRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    now = utcnow()
    with control_plane_session(reason="support_admin_update_ticket", auto_commit=True) as s:
        ticket = s.execute(
            select(SupportTicket).where(SupportTicket.id == ticket_id).with_for_update()
        ).scalar_one_or_none()
        if ticket is None:
            raise NotFoundError("Support ticket not found.")
        before = {
            "status": ticket.status,
            "priority": ticket.priority,
            "assignedAdminId": ticket.assigned_admin_id,
        }
        if payload.assign_to_me:
            ticket.assigned_admin_id = admin_id
        elif payload.assigned_admin_id is not None:
            ticket.assigned_admin_id = payload.assigned_admin_id
        if payload.priority is not None:
            ticket.priority = payload.priority
        if payload.status is not None:
            ticket.status = payload.status
            ticket.closed_at = now if payload.status == "closed" else None
        s.flush()

        write_audit_log(
            s,
            actor_type="SUPER_ADMIN",
            actor_id=admin_id,
            tenant_id=ticket.tenant_id,
            action="admin.support_ticket_updated",
            resource_type="support_ticket",
            resource_id=ticket.id,
            outcome="SUCCESS",
            before=before,
            after={
                "status": ticket.status,
                "priority": ticket.priority,
                "assignedAdminId": ticket.assigned_admin_id,
            },
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        tenant_name = s.execute(
            select(Tenant.name).where(Tenant.id == ticket.tenant_id)
        ).scalar_one_or_none()
        msgs = (
            s.execute(
                select(SupportTicketMessage).where(SupportTicketMessage.ticket_id == ticket.id)
            )
            .scalars()
            .all()
        )
        return _serialize_ticket(ticket, tenant_name=tenant_name, messages=msgs)


def reply_admin_ticket(
    *,
    admin_id: str,
    ticket_id: str,
    payload: TicketMessageCreateRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    now = utcnow()
    with control_plane_session(reason="support_admin_reply_ticket", auto_commit=True) as s:
        ticket = s.execute(
            select(SupportTicket).where(SupportTicket.id == ticket_id).with_for_update()
        ).scalar_one_or_none()
        if ticket is None:
            raise NotFoundError("Support ticket not found.")

        msg = SupportTicketMessage(
            id=new_uuid(),
            ticket_id=ticket.id,
            tenant_id=ticket.tenant_id,
            sender_type="SUPER_ADMIN",
            sender_id=admin_id,
            body=payload.body,
            created_at=now,
        )
        s.add(msg)
        ticket.last_reply_at = now
        ticket.last_reply_by = "SUPER_ADMIN"
        if ticket.assigned_admin_id is None:
            ticket.assigned_admin_id = admin_id
        if payload.next_status is not None:
            ticket.status = payload.next_status
            ticket.closed_at = now if payload.next_status == "closed" else None
        elif ticket.status == "open":
            ticket.status = "waiting_owner"
        s.flush()

        write_audit_log(
            s,
            actor_type="SUPER_ADMIN",
            actor_id=admin_id,
            tenant_id=ticket.tenant_id,
            action="admin.support_ticket_replied",
            resource_type="support_ticket",
            resource_id=ticket.id,
            outcome="SUCCESS",
            after={"status": ticket.status},
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        tenant_name = s.execute(
            select(Tenant.name).where(Tenant.id == ticket.tenant_id)
        ).scalar_one_or_none()
        msgs = (
            s.execute(
                select(SupportTicketMessage).where(SupportTicketMessage.ticket_id == ticket.id)
            )
            .scalars()
            .all()
        )
        return _serialize_ticket(ticket, tenant_name=tenant_name, messages=msgs)
