from sqlalchemy import func, select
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


# ---------------------------------------------------------------------------
# Assignments — read
# ---------------------------------------------------------------------------

async def get_assignment_by_ticket(
    db: AsyncSession, ticket_id: int
) -> TicketAssignment | None:
    """
    The ticket's assignment row, regardless of `ended_at`.

    Use for reads and visibility checks — a resolved ticket's row still
    exists (with `ended_at` set), and should be returned.
    """
    result = await db.execute(
        select(TicketAssignment).where(TicketAssignment.ticket_id == ticket_id)
    )
    return result.scalar_one_or_none()


async def get_active_assignment(
    db: AsyncSession, ticket_id: int
) -> TicketAssignment | None:
    """
    The ticket's assignment row ONLY if `ended_at IS NULL`.

    Use for write paths that require an active assignment.
    """
    result = await db.execute(
        select(TicketAssignment).where(
            TicketAssignment.ticket_id == ticket_id,
            TicketAssignment.ended_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


# ---------------------------------------------------------------------------
# Tickets — read (single)
# ---------------------------------------------------------------------------

async def get_ticket_by_id(db: AsyncSession, ticket_id: int) -> Ticket | None:
    return await db.get(Ticket, ticket_id)


async def get_ticket_for_update(
    db: AsyncSession, ticket_id: int
) -> Ticket | None:
    """
    Lock the ticket row for the duration of the transaction.

    Use in write services (assign, release, resolve, change-status) to
    serialize concurrent mutations on the same ticket.
    """
    result = await db.execute(
        select(Ticket)
        .where(Ticket.id == ticket_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return result.scalar_one_or_none()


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

    # `ended_at` is only meaningful for "me" and "unassigned".
    # For "all", we want every ticket in the department — including
    # resolved ones whose assignment row has `ended_at` set.
    if assigned == "me":
        # All assignments with my name — active OR resolved.
        conditions.append(TicketAssignment.assigned_to == user_id)
    elif assigned == "unassigned":
        # Tickets waiting to be claimed. ended_at must be NULL so we don't
        # include resolved tickets whose assignee was released (shouldn't
        # happen given the workflow, but defensive).
        conditions.append(
            TicketAssignment.ended_at.is_(None),
            TicketAssignment.assigned_to.is_(None),
        )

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
        .order_by(Ticket.id.desc())
    )
    for c in conditions:
        stmt = stmt.where(c)

    stmt = stmt.offset(offset).limit(limit)
    result = await db.execute(stmt)
    return list(result.scalars().unique().all())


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
# Status history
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