import math
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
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
) -> Ticket:
    """
    Load ticket + active assignment. 404 if ticket doesn't exist OR if it's
    routed to a department the operator doesn't belong to.
    """
    ticket = await repo.get_ticket_by_id(db, ticket_id)
    if ticket is None:
        raise HTTPException(404, "Ticket not found")

    assignment = await repo.get_active_assignment(db, ticket_id)
    if assignment is None or assignment.department_id is None:
        # No active assignment OR no department → invisible to operators
        raise HTTPException(404, "Ticket not found")

    if department_ids is None:
        department_ids = await _get_operator_department_ids(db, user_id)

    if assignment.department_id not in department_ids:
        raise HTTPException(404, "Ticket not found")

    return ticket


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
    """Build TicketOut for a single ticket (used by detail and action endpoints)."""
    assignment = await repo.get_active_assignment(db, ticket.id)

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
        # Operator belongs to no departments → empty list, not an error
        return TicketListOut(
            items=[], total=0, page=page, size=size, pages=0
        )

    if department_id is not None:
        if department_id not in my_department_ids:
            raise HTTPException(
                403, "You are not a member of this department"
            )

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

    # Batch lookups for N+1 avoidance
    assignments_by_ticket: dict[int, TicketAssignment] = {}
    for t in tickets:
        a = await repo.get_active_assignment(db, t.id)
        if a is not None:
            assignments_by_ticket[t.id] = a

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
    ticket = await _assert_ticket_in_my_departments(
        db, ticket_id=ticket_id, user_id=user_id
    )
    return await _build_ticket_out_single(db, ticket)


# ---------------------------------------------------------------------------
# TICKETS — assignment actions
# ---------------------------------------------------------------------------

async def assign_to_self_service(
    db: AsyncSession,
    *,
    ticket_id: int,
    user_id: int,
    note: str | None = None,
) -> TicketOut:
    ticket = await _assert_ticket_in_my_departments(
        db, ticket_id=ticket_id, user_id=user_id
    )

    current = await repo.get_active_assignment(db, ticket_id)
    if current is not None and current.assigned_to is not None:
        raise HTTPException(409, "Ticket is already assigned to someone")

    try:
        # End any orphan assignment (assigned_to NULL but still active) first
        if current is not None:
            await repo.end_assignment(db, current)

        await repo.create_assignment(
            db,
            ticket_id=ticket_id,
            department_id=current.department_id if current else None,
            assigned_to=user_id,
            assigned_by=user_id,
            note=note,
        )

        await repo.insert_status_history(
            db,
            ticket_id=ticket_id,
            changed_by=user_id,
            old_status=ticket.status,
            new_status="in_progress",
            note=note or "Claimed by operator",
        )
        ticket.status = "in_progress"
        ticket.closed_at = None

        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            409, "Ticket was claimed by another operator just now"
        )

    return await _build_ticket_out_single(db, ticket)


async def release_ticket_service(
    db: AsyncSession,
    *,
    ticket_id: int,
    user_id: int,
    note: str | None = None,
) -> TicketOut:
    ticket = await _assert_ticket_in_my_departments(
        db, ticket_id=ticket_id, user_id=user_id
    )

    assignment = await repo.get_active_assignment(db, ticket_id)
    if assignment is None or assignment.assigned_to != user_id:
        raise HTTPException(403, "Ticket is not assigned to you")

    if ticket.status == "resolved":
        raise HTTPException(400, "Cannot release a resolved ticket")

    old_status = ticket.status
    await repo.end_assignment(db, assignment)

    await repo.insert_status_history(
        db,
        ticket_id=ticket_id,
        changed_by=user_id,
        old_status=old_status,
        new_status="registered",
        note=note or "Released back to queue by operator",
    )
    ticket.status = "registered"
    ticket.closed_at = None

    await db.commit()
    return await _build_ticket_out_single(db, ticket)


async def resolve_ticket_service(
    db: AsyncSession,
    *,
    ticket_id: int,
    user_id: int,
    note: str | None = None,
) -> TicketOut:
    ticket = await _assert_ticket_in_my_departments(
        db, ticket_id=ticket_id, user_id=user_id
    )

    assignment = await repo.get_active_assignment(db, ticket_id)
    if assignment is None or assignment.assigned_to != user_id:
        raise HTTPException(403, "Ticket is not assigned to you")

    if ticket.status == "resolved":
        raise HTTPException(400, "Ticket is already resolved")

    if ticket.status not in ("in_progress", "waiting_for_student"):
        raise HTTPException(
            400,
            "Cannot resolve a ticket that isn't in progress or waiting for student",
        )

    old_status = ticket.status
    await repo.end_assignment(db, assignment)

    await repo.insert_status_history(
        db,
        ticket_id=ticket_id,
        changed_by=user_id,
        old_status=old_status,
        new_status="resolved",
        note=note or "Resolved by operator",
    )
    ticket.status = "resolved"
    ticket.closed_at = datetime.now(timezone.utc)

    await db.commit()
    return await _build_ticket_out_single(db, ticket)


async def change_ticket_status_service(
    db: AsyncSession,
    *,
    ticket_id: int,
    user_id: int,
    new_status: str,
) -> TicketOut:
    ticket = await _assert_ticket_in_my_departments(
        db, ticket_id=ticket_id, user_id=user_id
    )

    assignment = await repo.get_active_assignment(db, ticket_id)
    if assignment is None or assignment.assigned_to != user_id:
        raise HTTPException(403, "Ticket is not assigned to you")

    ALLOWED_TRANSITIONS = {
        "in_progress": {"waiting_for_student"},
        "waiting_for_student": {"in_progress"},
    }
    if new_status not in ALLOWED_TRANSITIONS.get(ticket.status, set()):
        raise HTTPException(
            400,
            f"Invalid transition: {ticket.status} → {new_status}",
        )

    old_status = ticket.status
    await repo.insert_status_history(
        db,
        ticket_id=ticket_id,
        changed_by=user_id,
        old_status=old_status,
        new_status=new_status,
        note=None,
    )
    ticket.status = new_status

    await db.commit()
    return await _build_ticket_out_single(db, ticket)


# ---------------------------------------------------------------------------
# MESSAGES
# ---------------------------------------------------------------------------

async def list_messages_service(
    db: AsyncSession, *, ticket_id: int, user_id: int
) -> list[MessageOut]:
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
    ticket = await _assert_ticket_in_my_departments(
        db, ticket_id=ticket_id, user_id=user_id
    )

    assignment = await repo.get_active_assignment(db, ticket_id)
    if assignment is None or assignment.assigned_to != user_id:
        raise HTTPException(403, "Ticket is not assigned to you")

    if ticket.status == "resolved":
        raise HTTPException(400, "Ticket is resolved; cannot post new messages")

    message = await repo.create_message(
        db,
        ticket_id=ticket_id,
        sender_id=user_id,
        body=body,
        is_internal=is_internal,
    )
    await db.commit()

    return MessageOut(
        id=message.id,
        ticket_id=message.ticket_id,
        sender_id=message.sender_id,
        body=message.body,
        is_internal=message.is_internal,
        created_at=message.created_at,
    )