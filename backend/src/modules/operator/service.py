import math
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from src.modules.operator import repository as repo
from src.modules.operator.models import TicketAssignment
from src.modules.operator.validation import (
    DepartmentOut,
    MessageOut,
    TicketListOut,
    TicketOut,
    _AssigneeSummary,
    _CreatorSummary,
)
from src.modules.student.models import Ticket


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _get_operator_department_ids(db: AsyncSession, user_id: int) -> list[int]:
    return await repo.list_operator_department_ids(db, user_id)


async def _assert_ticket_in_my_departments(
    db: AsyncSession,
    *,
    ticket_id: int,
    user_id: int,
    department_ids: list[int] | None = None,
) -> tuple[Ticket, TicketAssignment]:
    """
    Load ticket + its assignment row (regardless of ended_at). Raise 404 if:
      - the ticket doesn't exist
      - the ticket isn't routed to a department
      - the department isn't one the operator belongs to
    Returns the ticket and its assignment row.
    """
    ticket = await repo.get_ticket_by_id(db, ticket_id)
    if ticket is None:
        raise HTTPException(404, "Ticket not found")

    assignment = await repo.get_assignment_by_ticket(db, ticket_id)
    if assignment is None:
        raise HTTPException(404, "Ticket not found")

    if department_ids is None:
        department_ids = await _get_operator_department_ids(db, user_id)

    if assignment.department_id not in department_ids:
        raise HTTPException(404, "Ticket not found")

    return ticket, assignment


async def _assert_ticket_in_my_departments_locked(
    db: AsyncSession,
    *,
    ticket_id: int,
    user_id: int,
    department_ids: list[int] | None = None,
) -> tuple[Ticket, TicketAssignment]:
    """
    Same as _assert_ticket_in_my_departments, but locks the ticket row first
    to serialize concurrent mutations. Must be called inside a write service.
    """
    ticket = await repo.get_ticket_for_update(db, ticket_id)
    if ticket is None:
        raise HTTPException(404, "Ticket not found")

    assignment = await repo.get_assignment_by_ticket(db, ticket_id)
    if assignment is None:
        raise HTTPException(404, "Ticket not found")

    if department_ids is None:
        department_ids = await _get_operator_department_ids(db, user_id)

    if assignment.department_id not in department_ids:
        raise HTTPException(404, "Ticket not found")

    return ticket, assignment


def _build_ticket_out(
    ticket: Ticket,
    *,
    assignment: TicketAssignment | None,
    creator,
    category_name: str | None,
    assigned_user,
) -> TicketOut:
    return TicketOut(
        id=ticket.id,
        tracking_number=ticket.tracking_number,
        title=ticket.title,
        description=ticket.description,
        status=ticket.status,
        category_id=ticket.category_id,
        category_name=category_name,
        creator=_CreatorSummary(
            id=creator.id if creator else 0,
            username=creator.username if creator else "unknown",
            full_name=creator.full_name if creator else None,
            student_number=creator.student_number if creator else None,
        ),
        assigned_to=(
            _AssigneeSummary(
                id=assigned_user.id,
                full_name=assigned_user.full_name,
            )
            if assigned_user
            else None
        ),
        department_id=assignment.department_id if assignment else None,
        created_at=ticket.created_at,
        updated_at=ticket.updated_at,
        closed_at=ticket.closed_at,
    )


async def _build_ticket_out_single(
    db: AsyncSession, ticket: Ticket
) -> TicketOut:
    """Build TicketOut for a single ticket. Reads assignment regardless of ended_at."""
    assignment = await repo.get_assignment_by_ticket(db, ticket.id)

    creator = (
        (await repo.list_users_by_ids(db, [ticket.creator_id]))[0]
        if ticket.creator_id
        else None
    )
    assigned_user = None
    if assignment and assignment.assigned_to:
        users = await repo.list_users_by_ids(db, [assignment.assigned_to])
        assigned_user = users[0] if users else None

    category_name = None
    if ticket.category_id:
        cats = await repo.list_categories_by_ids(db, [ticket.category_id])
        category_name = cats[0].name if cats else None

    return _build_ticket_out(
        ticket,
        assignment=assignment,
        creator=creator,
        category_name=category_name,
        assigned_user=assigned_user,
    )


# ---------------------------------------------------------------------------
# DEPARTMENTS
# ---------------------------------------------------------------------------

async def list_my_departments_service(
    db: AsyncSession, user_id: int
) -> list[DepartmentOut]:
    departments = await repo.list_operator_departments(db, user_id)
    return [
        DepartmentOut(id=d.id, name=d.name, description=d.description)
        for d in departments
    ]


# ---------------------------------------------------------------------------
# TICKETS — list + detail
# ---------------------------------------------------------------------------

async def list_department_tickets_service(
    db: AsyncSession,
    *,
    user_id: int,
    page: int,
    size: int,
    assigned: str,
    status: str | None = None,
    category_id: int | None = None,
    department_id: int | None = None,
    tracking_number: str | None = None,
) -> TicketListOut:
    my_department_ids = await _get_operator_department_ids(db, user_id)
    if not my_department_ids:
        return TicketListOut(items=[], total=0, page=page, size=size, pages=0)

    if department_id is not None and department_id not in my_department_ids:
        raise HTTPException(403, "You are not a member of this department")

    offset = (page - 1) * size

    total = await repo.count_tickets_in_departments(
        db,
        department_ids=my_department_ids,
        assigned=assigned,
        user_id=user_id,
        status=status,
        category_id=category_id,
        department_id=department_id,
        tracking_number=tracking_number,
    )
    tickets = await repo.list_tickets_in_departments(
        db,
        department_ids=my_department_ids,
        assigned=assigned,
        user_id=user_id,
        offset=offset,
        limit=size,
        status=status,
        category_id=category_id,
        department_id=department_id,
        tracking_number=tracking_number,
    )

    # Batch fetch assignments (one query, no N+1) — use get_assignment_by_ticket
    # semantics (any ended_at), since resolved tickets must appear.
    assignments_by_ticket: dict[int, TicketAssignment] = {}
    if tickets:
        # We can reuse list_users_by_ids / a small helper — but simplest:
        # loop is avoided by fetching assignments with one query.
        # We'll add a repo helper below; for now use a direct execute.
        from sqlalchemy import select
        from src.modules.operator.models import TicketAssignment as TA

        ticket_ids = [t.id for t in tickets]
        result = await db.execute(
            select(TA).where(TA.ticket_id.in_(ticket_ids))
        )
        for a in result.scalars().all():
            assignments_by_ticket[a.ticket_id] = a

    user_ids: set[int] = set()
    category_ids: set[int] = set()
    for t in tickets:
        if t.creator_id:
            user_ids.add(t.creator_id)
        a = assignments_by_ticket.get(t.id)
        if a and a.assigned_to:
            user_ids.add(a.assigned_to)
        if t.category_id:
            category_ids.add(t.category_id)

    users = await repo.list_users_by_ids(db, list(user_ids))
    users_by_id = {u.id: u for u in users}

    categories = await repo.list_categories_by_ids(db, list(category_ids))
    categories_by_id = {c.id: c for c in categories}

    items = [
        _build_ticket_out(
            t,
            assignment=assignments_by_ticket.get(t.id),
            creator=users_by_id.get(t.creator_id) if t.creator_id else None,
            category_name=(
                categories_by_id[t.category_id].name
                if t.category_id and t.category_id in categories_by_id
                else None
            ),
            assigned_user=(
                users_by_id.get(assignments_by_ticket[t.id].assigned_to)
                if t.id in assignments_by_ticket
                and assignments_by_ticket[t.id].assigned_to
                else None
            ),
        )
        for t in tickets
    ]

    pages = math.ceil(total / size) if total > 0 else 0

    return TicketListOut(
        items=items,
        total=total,
        page=page,
        size=size,
        pages=pages,
    )


async def get_ticket_service(
    db: AsyncSession, *, ticket_id: int, user_id: int
) -> TicketOut:
    ticket, _ = await _assert_ticket_in_my_departments(
        db, ticket_id=ticket_id, user_id=user_id
    )
    return await _build_ticket_out_single(db, ticket)


# ---------------------------------------------------------------------------
# TICKETS — assignment actions (all write paths lock the ticket first)
# ---------------------------------------------------------------------------

async def assign_to_self_service(
    db: AsyncSession,
    *,
    ticket_id: int,
    user_id: int,
    note: str | None = None,
) -> TicketOut:
    ticket, assignment = await _assert_ticket_in_my_departments_locked(
        db, ticket_id=ticket_id, user_id=user_id
    )

    # Must be active (ended_at IS NULL) and unassigned and status=registered
    if assignment.ended_at is not None:
        raise HTTPException(409, "Ticket has been resolved; cannot claim it")
    if assignment.assigned_to is not None:
        raise HTTPException(409, "Ticket is already assigned to someone")
    if ticket.status != "registered":
        raise HTTPException(
            409,
            f"Cannot claim ticket: it is in status '{ticket.status}', expected 'registered'",
        )

    assignment.assigned_to = user_id
    assignment.assigned_by = user_id
    if note:
        assignment.note = note

    ticket.status = "in_progress"
    ticket.closed_at = None

    await repo.insert_status_history(
        db,
        ticket_id=ticket_id,
        changed_by=user_id,
        old_status="registered",
        new_status="in_progress",
        note=note or "Claimed by operator",
    )
    await db.commit()
    return await _build_ticket_out_single(db, ticket)


async def release_ticket_service(
    db: AsyncSession,
    *,
    ticket_id: int,
    user_id: int,
    note: str | None = None,
) -> TicketOut:
    ticket, assignment = await _assert_ticket_in_my_departments_locked(
        db, ticket_id=ticket_id, user_id=user_id
    )

    if assignment.ended_at is not None:
        raise HTTPException(409, "Ticket is resolved; nothing to release")
    if assignment.assigned_to != user_id:
        raise HTTPException(403, "Ticket is not assigned to you")
    if ticket.status == "resolved":
        raise HTTPException(409, "Cannot release a resolved ticket")

    old_status = ticket.status
    assignment.assigned_to = None
    assignment.assigned_by = None
    if note:
        assignment.note = note

    ticket.status = "registered"
    ticket.closed_at = None

    await repo.insert_status_history(
        db,
        ticket_id=ticket_id,
        changed_by=user_id,
        old_status=old_status,
        new_status="registered",
        note=note or "Released back to queue by operator",
    )
    await db.commit()
    return await _build_ticket_out_single(db, ticket)


async def change_ticket_status_service(
    db: AsyncSession,
    *,
    ticket_id: int,
    user_id: int,
    new_status: str,
) -> TicketOut:
    ticket, assignment = await _assert_ticket_in_my_departments_locked(
        db, ticket_id=ticket_id, user_id=user_id
    )

    if assignment.ended_at is not None:
        raise HTTPException(409, "Ticket is resolved; status cannot change")
    if assignment.assigned_to != user_id:
        raise HTTPException(403, "Ticket is not assigned to you")

    ALLOWED = {
        "in_progress": {"waiting_for_student"},
        "waiting_for_student": {"in_progress"},
    }
    if new_status not in ALLOWED.get(ticket.status, set()):
        raise HTTPException(
            400, f"Invalid transition: {ticket.status} → {new_status}"
        )

    old_status = ticket.status
    ticket.status = new_status

    await repo.insert_status_history(
        db,
        ticket_id=ticket_id,
        changed_by=user_id,
        old_status=old_status,
        new_status=new_status,
        note=None,
    )
    await db.commit()
    return await _build_ticket_out_single(db, ticket)


async def resolve_ticket_service(
    db: AsyncSession,
    *,
    ticket_id: int,
    user_id: int,
    note: str | None = None,
) -> TicketOut:
    ticket, assignment = await _assert_ticket_in_my_departments_locked(
        db, ticket_id=ticket_id, user_id=user_id
    )

    if assignment.ended_at is not None:
        raise HTTPException(409, "Ticket is already resolved")
    if assignment.assigned_to != user_id:
        raise HTTPException(403, "Ticket is not assigned to you")
    if ticket.status not in ("in_progress", "waiting_for_student"):
        raise HTTPException(
            409,
            f"Cannot resolve a ticket in status '{ticket.status}'",
        )

    now = datetime.now(timezone.utc)
    old_status = ticket.status

    assignment.ended_at = now
    # assigned_to stays as-is — history preserved (who resolved it)
    ticket.status = "resolved"
    ticket.closed_at = now

    await repo.insert_status_history(
        db,
        ticket_id=ticket_id,
        changed_by=user_id,
        old_status=old_status,
        new_status="resolved",
        note=note or "Resolved by operator",
    )
    await db.commit()
    return await _build_ticket_out_single(db, ticket)


# ---------------------------------------------------------------------------
# MESSAGES
# ---------------------------------------------------------------------------

async def list_messages_service(
    db: AsyncSession, *, ticket_id: int, user_id: int
) -> list[MessageOut]:
    # Visibility check — resolved tickets still accessible via get_assignment_by_ticket
    await _assert_ticket_in_my_departments(
        db, ticket_id=ticket_id, user_id=user_id
    )

    messages = await repo.list_all_messages(db, ticket_id)
    return [
        MessageOut(
            id=m.id,
            ticket_id=m.ticket_id,
            sender_id=m.sender_id,
            body=m.body,
            is_internal=m.is_internal,
            created_at=m.created_at,
        )
        for m in messages
    ]


async def post_message_service(
    db: AsyncSession,
    *,
    ticket_id: int,
    user_id: int,
    body: str,
    is_internal: bool,
) -> MessageOut:
    ticket, assignment = await _assert_ticket_in_my_departments_locked(
        db, ticket_id=ticket_id, user_id=user_id
    )

    if assignment.ended_at is not None:
        raise HTTPException(409, "Ticket is resolved; cannot post messages")
    if assignment.assigned_to != user_id:
        raise HTTPException(403, "Ticket is not assigned to you")
    if ticket.status == "resolved":
        raise HTTPException(409, "Ticket is resolved; cannot post messages")

    message = await repo.create_message(
        db,
        ticket_id=ticket_id,
        sender_id=user_id,
        body=body,
        is_internal=is_internal,
    )
    ticket.updated_at = datetime.now(timezone.utc)
    await db.commit()

    return MessageOut(
        id=message.id,
        ticket_id=message.ticket_id,
        sender_id=message.sender_id,
        body=message.body,
        is_internal=message.is_internal,
        created_at=message.created_at,
    )