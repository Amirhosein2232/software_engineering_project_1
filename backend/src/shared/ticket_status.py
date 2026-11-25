from sqlalchemy.ext.asyncio import AsyncSession

from src.modules.student.models import Ticket
from src.modules.operator.models import TicketStatusHistory


async def transition_status(
    db: AsyncSession,
    ticket: Ticket,
    new_status: str,
    *,
    changed_by: int | None,
    note: str | None = None,
) -> None:
    """
    Update a ticket's status AND log the transition in ticket_status_history.

    Does NOT commit — the caller owns the transaction boundary so that
    multi-step operations (e.g., department deletion) can commit atomically.

    Call this EVERY time ticket.status changes. The history table is the
    audit log; skipping the insert leaves a gap that no one can explain later.
    """
    old_status = ticket.status
    if old_status == new_status:
        return  # no-op, nothing to log

    ticket.status = new_status
    db.add(
        TicketStatusHistory(
            ticket_id=ticket.id,
            changed_by=changed_by,
            old_status=old_status,
            new_status=new_status,
            note=note,
        )
    )