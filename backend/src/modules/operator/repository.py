from datetime import datetime, timezone

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.modules.admin.models import Category, Department, DepartmentMember
from src.modules.auth.models import User
from src.modules.operator.models import TicketAssignment, TicketStatusHistory
from src.modules.student.models import Message, Ticket


# ---------------------------------------------------------------------------
# Departments
# ---------------------------------------------------------------------------

async def list_operator_departments(
    db: AsyncSession, user_id: int
) -> list[Department]:
    """Departments the user is a member of, ordered by name."""
    result = await db.execute(
        select(Department)
        .join(DepartmentMember, DepartmentMember.department_id == Department.id)
        .where(DepartmentMember.user_id == user_id)
        .order_by(Department.name.asc())
    )
    return list(result.scalars().all())


async def list_operator_department_ids(
    db: AsyncSession, user_id: int
) -> list[int]:
    """Just the ids — cheaper than fetching full Department rows."""
    result = await db.execute(
        select(DepartmentMember.department_id).where(
            DepartmentMember.user_id == user_id
        )
    )
    return list(result.scalars().all())


async def get_department_by_id(
    db: AsyncSession, department_id: int
) -> Department | None:
    return await db.get(Department, department_id)


# ---------------------------------------------------------------------------
# Tickets — list (paginated, filtered)
# ---------------------------------------------------------------------------

def _build_ticket_list_filters(
    *,
    department_ids: list[int] | None,
    assigned: str,
    user_id: int,
    status: str | None,
    category_id: int | None,
    department_id: int | None,
    tracking_number: str | None,
):
    """Shared WHERE clauses for count and list."""
    conditions = []

    if department_ids is not None:
        conditions.append(TicketAssignment.department_id.in_(department_ids))
    if department_id is not None:
        conditions.append(TicketAssignment.department_id == department_id)
    if status is not None:
        conditions.append(Ticket.status == status)
    if category_id is not None:
        conditions.append(Ticket.category_id == category_id)
    if tracking_number is not None:
        conditions.append(Ticket.tracking_number == tracking_number)

    if assigned == "me":
        conditions.append(TicketAssignment.assigned_to == user_id)
    elif assigned == "unassigned":
        conditions.append(TicketAssignment.assigned_to.is_(None))

    return conditions


async def count_tickets_in_departments(
    db: AsyncSession,
    *,
    department_ids: list[int] | None,
    assigned: str,
    user_id: int,
    status: str | None = None,
    category_id: int | None = None,
    department_id: int | None = None,
    tracking_number: str | None = None,
) -> int:
    conditions = _build_ticket_list_filters(
        department_ids=department_ids,
        assigned=assigned,
        user_id=user_id,
        status=status,
        category_id=category_id,
        department_id=department_id,
        tracking_number=tracking_number,
    )

    stmt = (
        select(func.count(func.distinct(Ticket.id)))
        .select_from(Ticket)
        .join(TicketAssignment, TicketAssignment.ticket_id == Ticket.id)
        .where(TicketAssignment.ended_at.is_(None))
    )
    for c in conditions:
        stmt = stmt.where(c)

    result = await db.execute(stmt)
    return result.scalar_one()


async def list_tickets_in_departments(
    db: AsyncSession,
    *,
    department_ids: list[int] | None,
    assigned: str,
    user_id: int,
    offset: int,
    limit: int,
    status: str | None = None,
    category_id: int | None = None,
    department_id: int | None = None,
    tracking_number: str | None = None,
) -> list[Ticket]:
    conditions = _build_ticket_list_filters(
        department_ids=department_ids,
        assigned=assigned,
        user_id=user_id,
        status=status,
        category_id=category_id,
        department_id=department_id,
        tracking_number=tracking_number,
    )

    stmt = (
        select(Ticket)
        .join(TicketAssignment, TicketAssignment.ticket_id == Ticket.id)
        .where(TicketAssignment.ended_at.is_(None))
        .order_by(Ticket.id.desc())
    )
    for c in conditions:
        stmt = stmt.where(c)

    stmt = stmt.offset(offset).limit(limit)
    result = await db.execute(stmt)
    return list(result.scalars().unique().all())


# ---------------------------------------------------------------------------
# Tickets — read (single)
# ---------------------------------------------------------------------------

async def get_ticket_by_id(db: AsyncSession, ticket_id: int) -> Ticket | None:
    return await db.get(Ticket, ticket_id)


async def get_active_assignment(
    db: AsyncSession, ticket_id: int
) -> TicketAssignment | None:
    result = await db.execute(
        select(TicketAssignment).where(
            TicketAssignment.ticket_id == ticket_id,
            TicketAssignment.ended_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


# ---------------------------------------------------------------------------
# Batch lookups — used by services to avoid N+1
# ---------------------------------------------------------------------------

async def list_users_by_ids(
    db: AsyncSession, user_ids: list[int]
) -> list[User]:
    if not user_ids:
        return []
    result = await db.execute(select(User).where(User.id.in_(user_ids)))
    return list(result.scalars().all())


async def list_categories_by_ids(
    db: AsyncSession, category_ids: list[int]
) -> list[Category]:
    if not category_ids:
        return []
    result = await db.execute(
        select(Category).where(Category.id.in_(category_ids))
    )
    return list(result.scalars().all())


async def list_departments_by_ids(
    db: AsyncSession, department_ids: list[int]
) -> list[Department]:
    if not department_ids:
        return []
    result = await db.execute(
        select(Department).where(Department.id.in_(department_ids))
    )
    return list(result.scalars().all())


# ---------------------------------------------------------------------------
# Tickets — assignment actions
# ---------------------------------------------------------------------------

async def create_assignment(
    db: AsyncSession,
    *,
    ticket_id: int,
    department_id: int | None,
    assigned_to: int | None,
    assigned_by: int | None,
    note: str | None = None,
) -> TicketAssignment:
    assignment = TicketAssignment(
        ticket_id=ticket_id,
        department_id=department_id,
        assigned_to=assigned_to,
        assigned_by=assigned_by,
        note=note,
    )
    db.add(assignment)
    await db.flush()
    return assignment


async def end_assignment(
    db: AsyncSession, assignment: TicketAssignment
) -> None:
    assignment.ended_at = datetime.now(timezone.utc)
    await db.flush()


async def delete_assignments_for_ticket(
    db: AsyncSession, ticket_id: int
) -> None:
    await db.execute(
        delete(TicketAssignment).where(TicketAssignment.ticket_id == ticket_id)
    )


# ---------------------------------------------------------------------------
# Tickets — status update
# ---------------------------------------------------------------------------

async def update_ticket_status(
    db: AsyncSession, ticket: Ticket, new_status: str
) -> None:
    ticket.status = new_status
    if new_status == "resolved":
        ticket.closed_at = datetime.now(timezone.utc)
    elif new_status == "registered":
        ticket.closed_at = None


# ---------------------------------------------------------------------------
# Messages
# ---------------------------------------------------------------------------

async def list_all_messages(
    db: AsyncSession, ticket_id: int
) -> list[Message]:
    """All messages on a ticket (including internal), oldest first."""
    result = await db.execute(
        select(Message)
        .where(Message.ticket_id == ticket_id)
        .order_by(Message.created_at.asc())
    )
    return list(result.scalars().all())


async def create_message(
    db: AsyncSession,
    *,
    ticket_id: int,
    sender_id: int,
    body: str,
    is_internal: bool,
) -> Message:
    message = Message(
        ticket_id=ticket_id,
        sender_id=sender_id,
        body=body,
        is_internal=is_internal,
    )
    db.add(message)
    await db.flush()
    return message


# ---------------------------------------------------------------------------
# Status history (used for the history insert in transition_status)
# ---------------------------------------------------------------------------

async def insert_status_history(
    db: AsyncSession,
    *,
    ticket_id: int,
    changed_by: int | None,
    old_status: str | None,
    new_status: str,
    note: str | None = None,
) -> None:
    db.add(
        TicketStatusHistory(
            ticket_id=ticket_id,
            changed_by=changed_by,
            old_status=old_status,
            new_status=new_status,
            note=note,
        )
    )
    await db.flush()