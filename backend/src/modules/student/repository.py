import secrets
from datetime import datetime, timezone

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.modules.admin.models import Category
from src.modules.student.models import Message, Ticket


# ---------------------------------------------------------------------------
# Categories — read
# ---------------------------------------------------------------------------

async def list_all_categories(db: AsyncSession) -> list[Category]:
    """Fetch every category once. Caller maps category_id -> name in Python."""
    result = await db.execute(select(Category).order_by(Category.name.asc()))
    return list(result.scalars().all())


async def get_category_by_id(
    db: AsyncSession, category_id: int
) -> Category | None:
    return await db.get(Category, category_id)


# ---------------------------------------------------------------------------
# Tickets — read
# ---------------------------------------------------------------------------

async def get_ticket_by_id(db: AsyncSession, ticket_id: int) -> Ticket | None:
    return await db.get(Ticket, ticket_id)


async def count_tickets_by_creator(
    db: AsyncSession,
    *,
    creator_id: int,
    status: str | None = None,
    category_id: int | None = None,
) -> int:
    stmt = select(func.count(Ticket.id)).where(Ticket.creator_id == creator_id)

    if status is not None:
        stmt = stmt.where(Ticket.status == status)
    if category_id is not None:
        stmt = stmt.where(Ticket.category_id == category_id)

    result = await db.execute(stmt)
    return result.scalar_one()


async def list_tickets_by_creator(
    db: AsyncSession,
    *,
    creator_id: int,
    offset: int,
    limit: int,
    status: str | None = None,
    category_id: int | None = None,
) -> list[Ticket]:
    stmt = (
        select(Ticket)
        .where(Ticket.creator_id == creator_id)
        .order_by(Ticket.id.desc())
    )

    if status is not None:
        stmt = stmt.where(Ticket.status == status)
    if category_id is not None:
        stmt = stmt.where(Ticket.category_id == category_id)

    stmt = stmt.offset(offset).limit(limit)
    result = await db.execute(stmt)
    return list(result.scalars().all())


# ---------------------------------------------------------------------------
# Tickets — write
# ---------------------------------------------------------------------------

async def tracking_number_exists(db: AsyncSession, tracking_number: str) -> bool:
    result = await db.execute(
        select(Ticket.id).where(Ticket.tracking_number == tracking_number)
    )
    return result.scalar_one_or_none() is not None


async def create_ticket(
    db: AsyncSession,
    *,
    tracking_number: str,
    creator_id: int,
    category_id: int,
    title: str,
    description: str,
) -> Ticket:
    ticket = Ticket(
        tracking_number=tracking_number,
        creator_id=creator_id,
        category_id=category_id,
        title=title,
        description=description,
        status="registered",
    )
    db.add(ticket)
    await db.commit()
    await db.refresh(ticket)
    return ticket


async def update_ticket_fields(
    db: AsyncSession,
    ticket: Ticket,
    *,
    fields: dict,
) -> Ticket:
    for key, value in fields.items():
        setattr(ticket, key, value)
    await db.commit()
    await db.refresh(ticket)
    return ticket


async def delete_ticket(db: AsyncSession, ticket: Ticket) -> None:
    await db.delete(ticket)
    await db.commit()


# ---------------------------------------------------------------------------
# Messages — read
# ---------------------------------------------------------------------------

async def list_public_messages(
    db: AsyncSession, ticket_id: int
) -> list[Message]:
    """Return only public (is_internal=false) messages, oldest first."""
    result = await db.execute(
        select(Message)
        .where(
            Message.ticket_id == ticket_id,
            Message.is_internal.is_(False),
        )
        .order_by(Message.created_at.asc())
    )
    return list(result.scalars().all())


# ---------------------------------------------------------------------------
# Messages — write
# ---------------------------------------------------------------------------

async def create_message(
    db: AsyncSession,
    *,
    ticket_id: int,
    sender_id: int,
    body: str,
) -> Message:
    message = Message(
        ticket_id=ticket_id,
        sender_id=sender_id,
        body=body,
        is_internal=False,  # students can never create internal notes
    )
    db.add(message)
    await db.commit()
    await db.refresh(message)
    return message