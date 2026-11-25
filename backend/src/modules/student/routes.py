from fastapi import APIRouter, Depends, Query, Response, status, Path
from sqlalchemy.ext.asyncio import AsyncSession

from src.modules.auth.models import User
from src.modules.student.validation import (
    CategoryOut,
    MessageCreateRequest,
    MessageOut,
    TicketCreateRequest,
    TicketListOut,
    TicketOut,
    TicketUpdateRequest,
)
from src.shared.dependencies import get_current_user
from src.modules.student import service
from src.shared.database import get_db

from typing import Literal

router = APIRouter()
TicketStatus = Literal["registered", "in_progress", "waiting_for_student", "resolved"]

# ==========================================
# CATEGORIES (read-only, for the create form)
# ==========================================

@router.get(
    "/categories",
    response_model=list[CategoryOut],
    summary="List ticket categories",
    tags=["CATEGORIES"],
)
async def list_categories(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),

):
    """
    Get all available ticket categories.

    Use this to fill the category dropdown when creating a new ticket.
    """
    return await service.list_categories_service(db)


# ==========================================
# TICKETS - CRUD
# ==========================================

@router.post(
    "/tickets",
    response_model=TicketOut,
    status_code=status.HTTP_201_CREATED,
    summary="Create a ticket",
    tags=["TICKETS - CRUD"],
)
async def create_ticket(
    payload: TicketCreateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    **Submit a new support ticket.**

    - New tickets always start with the status `registered`.
    - A unique `tracking_number` is generated automatically (format:
      `T-YYYYMMDD-XXXXXX`).
    - The creator is the caller — cannot be forged.
    - Returns the newly created ticket, including its `id` and
      `tracking_number`.

    **Errors:**
    - `404 Not Found` — the specified `category_id` doesn't exist
    - `422 Unprocessable Entity` — validation failed (missing title/description,
      invalid category_id format)
    """
    return await service.create_ticket_service(
        db,
        creator_id=user.id,
        category_id=payload.category_id,
        title=payload.title,
        description=payload.description,
    )


@router.get(
    "/tickets",
    response_model=TicketListOut,
    summary="List my tickets",
    tags=["TICKETS - CRUD"],
)
async def list_my_tickets(
    user: User = Depends(get_current_user),
    page: int = Query(1, ge=1, description="Page number (starts at 1)"),
    size: int = Query(20, ge=1, le=100, description="Number of tickets per page (max 100)"),
    status_filter: TicketStatus  | None = Query(
        None,
        alias="status",
        description="Filter by status: `registered`, `in_progress`, "
                    "`waiting_for_student`, or `resolved`",
    ),
    category_id: int | None = Query(None, ge=1, description="Filter by category ID"),
    db: AsyncSession = Depends(get_db),
):
    """
    Get a paginated list of your support tickets, ordered from newest to oldest.

    You can optionally filter the list by `status` or `category_id`.
    """
    return await service.list_my_tickets_service(
        db,
        creator_id=user.id,
        page=page,
        size=size,
        status=status_filter,
        category_id=category_id,
    )


@router.get(
    "/tickets/{ticket_id}",
    response_model=TicketOut,
    summary="Get ticket details",
    tags=["TICKETS - CRUD"],
)
async def get_my_ticket(
    ticket_id: int = Path(ge=1, description="Ticket ID"),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Get the full details of a specific ticket you own.

    Returns a **404 Not Found** error if the ticket doesn't exist or belongs to someone else.
    """
    return await service.get_my_ticket_service(
        db, ticket_id=ticket_id, creator_id=user.id
    )


@router.patch(
    "/tickets/{ticket_id}",
    response_model=TicketOut,
    summary="Edit my ticket",
    tags=["TICKETS - CRUD"],
)
async def update_my_ticket(
    payload: TicketUpdateRequest,
    ticket_id: int = Path(ge=1, description="Ticket ID"),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Update the `title` or `description` of your ticket.

    - You can only edit a ticket while its status is `registered`.
    - Once support starts working on it, editing is locked. Send a message instead to add more details.
    - Only include the fields you want to change.
    """
    return await service.update_my_ticket_service(
        db,
        ticket_id=ticket_id,
        creator_id=user.id,
        payload_data=payload.model_dump(exclude_unset=True),
    )


@router.delete(
    "/tickets/{ticket_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete my ticket",
    tags=["TICKETS - CRUD"],
)
async def delete_my_ticket(
    ticket_id: int = Path(ge=1, description="Ticket ID"),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Permanently delete one of your tickets.

    - You can only delete a ticket while its status is `registered`.
    - Once support responds or changes the status, the ticket can no longer be deleted.
    """
    await service.delete_my_ticket_service(
        db, ticket_id=ticket_id, creator_id=user.id
    )
    return Response(status_code=204)


# ==========================================
# MESSAGES
# ==========================================

@router.get(
    "/tickets/{ticket_id}/messages",
    response_model=list[MessageOut],
    summary="List ticket messages",
    tags=["MESSAGES"],
)
async def list_ticket_messages(
    ticket_id: int = Path(ge=1, description="Ticket ID"),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Get all messages on your ticket, ordered from oldest to newest.

    Private internal notes made by support staff are hidden.
    """
    return await service.list_ticket_messages_service(
        db, ticket_id=ticket_id, creator_id=user.id
    )


@router.post(
    "/tickets/{ticket_id}/messages",
    response_model=MessageOut,
    status_code=status.HTTP_201_CREATED,
    summary="Post a message",
    tags=["MESSAGES"],
)
async def post_ticket_message(
    payload: MessageCreateRequest,
    ticket_id: int = Path(ge=1, description="Ticket ID"),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Reply to your ticket with a new message.

    - You can only send messages when the ticket status is `in_progress` or `waiting_for_student`.
    - Messaging is disabled if the ticket is still `registered` or already `resolved`.
    """
    return await service.post_ticket_message_service(
        db, ticket_id=ticket_id, creator_id=user.id, body=payload.body
    )