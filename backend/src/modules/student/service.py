import math
import secrets
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.modules.catalog import repository as catalog_repo
from src.modules.catalog.models import Category
from src.modules.student import repository as repo
from src.modules.tickets.models import Message, Ticket
from src.modules.student.validation import (
    CategoryOut,
    MessageOut,
    TicketListOut,
    TicketOut,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _generate_tracking_number() -> str:
    """Format: T-YYYYMMDD-XXXXXX (e.g., T-20261123-A3F9K2)."""
    date_part = datetime.now(timezone.utc).strftime("%Y%m%d")
    random_part = secrets.token_hex(3).upper()
    return f"T-{date_part}-{random_part}"


def _ticket_to_out(ticket: Ticket, category: Category | None) -> TicketOut:
    return TicketOut(
        id=ticket.id,
        tracking_number=ticket.tracking_number,
        title=ticket.title,
        description=ticket.description,
        status=ticket.status,
        category_id=ticket.category_id,
        category_name=category.name if category else None,
        creator_id=ticket.creator_id,
        created_at=ticket.created_at,
        updated_at=ticket.updated_at,
        closed_at=ticket.closed_at,
    )


def _message_to_out(message: Message) -> MessageOut:
    return MessageOut(
        id=message.id,
        ticket_id=message.ticket_id,
        sender_id=message.sender_id,
        body=message.body,
        created_at=message.created_at,
    )


async def _get_owned_ticket_or_404(
    db: AsyncSession, ticket_id: int, creator_id: int
) -> Ticket:
    """Fetch a ticket by id, ensuring it belongs to the caller. 404 otherwise."""
    ticket = await repo.get_ticket_by_id(db, ticket_id)
    if ticket is None or ticket.creator_id != creator_id:
        raise HTTPException(404, "Ticket not found")
    return ticket


async def _build_ticket_out(db: AsyncSession, ticket: Ticket) -> TicketOut:
    """Helper to construct TicketOut, resolving category_name."""
    category = (
        await repo.get_category_by_id(db, ticket.category_id)
        if ticket.category_id
        else None
    )
    return _ticket_to_out(ticket, category)


# ---------------------------------------------------------------------------
# Categories
# ---------------------------------------------------------------------------

async def list_categories_service(db: AsyncSession) -> list[CategoryOut]:
    categories = await catalog_repo.list_categories(db)
    return [
        CategoryOut(id=c.id, name=c.name, description=c.description)
        for c in categories
    ]


# ---------------------------------------------------------------------------
# Tickets
# ---------------------------------------------------------------------------

async def create_ticket_service(
    db: AsyncSession,
    *,
    creator_id: int,
    category_id: int,
    title: str,
    description: str,
) -> TicketOut:
    # 1. Validate category exists
    category = await repo.get_category_by_id(db, category_id)
    if category is None:
        raise HTTPException(404, "Category not found")

    # 2. Insert, retrying on tracking-number collision (UNIQUE constraint).
    #    Pre-checking with a SELECT is redundant: the DB constraint is the
    #    source of truth, and a pre-check has a TOCTOU race anyway.
    max_attempts = 5
    for attempt in range(max_attempts):
        tracking = _generate_tracking_number()
        try:
            ticket = await repo.create_ticket(
                db,
                tracking_number=tracking,
                creator_id=creator_id,
                category_id=category_id,
                title=title,
                description=description,
            )
            await db.commit()
            return _ticket_to_out(ticket, category)
        except IntegrityError:
            await db.rollback()
            if attempt == max_attempts - 1:
                raise HTTPException(
                    500, "Could not generate a unique tracking number"
                )

    # Unreachable — the loop either returns or raises on the last attempt
    raise HTTPException(500, "Could not generate a unique tracking number")


async def list_my_tickets_service(
    db: AsyncSession,
    *,
    creator_id: int,
    page: int,
    size: int,
    status: str | None = None,
    category_id: int | None = None,
) -> TicketListOut:
    offset = (page - 1) * size

    total = await repo.count_tickets_by_creator(
        db,
        creator_id=creator_id,
        status=status,
        category_id=category_id,
    )
    tickets = await repo.list_tickets_by_creator(
        db,
        creator_id=creator_id,
        offset=offset,
        limit=size,
        status=status,
        category_id=category_id,
    )

    categories = await catalog_repo.list_categories(db)
    category_names = {c.id: c.name for c in categories}

    items = [
        TicketOut(
            id=t.id,
            tracking_number=t.tracking_number,
            title=t.title,
            description=t.description,
            status=t.status,
            category_id=t.category_id,
            category_name=category_names.get(t.category_id) if t.category_id else None,
            creator_id=t.creator_id,
            created_at=t.created_at,
            updated_at=t.updated_at,
            closed_at=t.closed_at,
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


async def get_my_ticket_service(
    db: AsyncSession,
    *,
    ticket_id: int,
    creator_id: int,
) -> TicketOut:
    ticket = await _get_owned_ticket_or_404(db, ticket_id, creator_id)
    return await _build_ticket_out(db, ticket)


async def update_my_ticket_service(
    db: AsyncSession,
    *,
    ticket_id: int,
    creator_id: int,
    payload_data: dict,
) -> TicketOut:
    ticket = await _get_owned_ticket_or_404(db, ticket_id, creator_id)

    if ticket.status != "registered":
        raise HTTPException(
            400,
            "Cannot edit ticket: it has already been picked up by support. "
            "Send a message instead to add more details.",
        )

    # Reject explicit null for required fields
    for required_field in ("title", "description"):
        if required_field in payload_data and payload_data[required_field] is None:
            raise HTTPException(422, f"`{required_field}` cannot be set to null")

    # Fetch category once — reused by both the no-op and update paths.
    # Safe to reuse within this request: nothing between here and the
    # final return mutates ticket.category_id.
    category = (
        await repo.get_category_by_id(db, ticket.category_id)
        if ticket.category_id
        else None
    )

    if not payload_data:
        return _ticket_to_out(ticket, category)

    try:
        updated = await repo.update_ticket_fields(db, ticket, fields=payload_data)
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "Conflict: invalid update")

    await db.commit()

    return _ticket_to_out(updated, category)


async def delete_my_ticket_service(
    db: AsyncSession,
    *,
    ticket_id: int,
    creator_id: int,
) -> None:
    ticket = await _get_owned_ticket_or_404(db, ticket_id, creator_id)

    if ticket.status != "registered":
        raise HTTPException(
            400,
            "Cannot delete ticket: it has already been picked up by support.",
        )

    await repo.delete_ticket(db, ticket)
    await db.commit()


# ---------------------------------------------------------------------------
# Messages
# ---------------------------------------------------------------------------

async def list_ticket_messages_service(
    db: AsyncSession,
    *,
    ticket_id: int,
    creator_id: int,
) -> list[MessageOut]:
    await _get_owned_ticket_or_404(db, ticket_id, creator_id)

    messages = await repo.list_public_messages(db, ticket_id)
    return [_message_to_out(m) for m in messages]


async def post_ticket_message_service(
    db: AsyncSession,
    *,
    ticket_id: int,
    creator_id: int,
    body: str,
) -> MessageOut:
    ticket = await _get_owned_ticket_or_404(db, ticket_id, creator_id)

    if ticket.status not in ("in_progress", "waiting_for_student"):
        raise HTTPException(
            400,
            "Cannot send message: tickets accept messages only while "
            "'in_progress' or 'waiting_for_student'.",
        )

    message = await repo.create_message(
        db,
        ticket_id=ticket_id,
        sender_id=creator_id,
        body=body,
    )

    # Touch updated_at; the same commit persists both the message and this.
    ticket.updated_at = datetime.now(timezone.utc)
    await db.commit()

    return _message_to_out(message)