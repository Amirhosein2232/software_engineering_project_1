from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.modules.catalog.models import Department, DepartmentMember, Category
from src.modules.auth.models import Role, User
from src.modules.tickets.models import TicketAssignment, TicketStatusHistory
from src.modules.tickets.models import Ticket
from src.modules.auth.repository import revoke_all_user_refresh_tokens
# ---------------------------------------------------------------------------
# Users — lookup by unique field
# ---------------------------------------------------------------------------

async def get_user_by_username(db: AsyncSession, username: str) -> User | None:
    result = await db.execute(select(User).where(User.username == username))
    return result.scalar_one_or_none()


async def get_user_by_email(db: AsyncSession, email: str) -> User | None:
    result = await db.execute(select(User).where(User.email == email))
    return result.scalar_one_or_none()


async def get_user_by_phone(db: AsyncSession, phone_number: str) -> User | None:
    result = await db.execute(select(User).where(User.phone_number == phone_number))
    return result.scalar_one_or_none()


async def get_user_by_student_number(
    db: AsyncSession, student_number: str
) -> User | None:
    result = await db.execute(
        select(User).where(User.student_number == student_number)
    )
    return result.scalar_one_or_none()


# ---------------------------------------------------------------------------
# Users — list (paginated, filtered)
# ---------------------------------------------------------------------------

async def count_users(
    db: AsyncSession,
    *,
    role_name: str | None = None,
    is_active: bool | None = None,
    search: str | None = None,
) -> int:
    stmt = select(func.count(User.id))

    if role_name is not None:
        stmt = stmt.join(Role, User.role_id == Role.id).where(Role.name == role_name)
    if is_active is not None:
        stmt = stmt.where(User.is_active.is_(is_active))
    if search:
        pattern = f"%{search}%"
        stmt = stmt.where(
            or_(
                User.username.ilike(pattern),
                User.email.ilike(pattern),
                User.phone_number.ilike(pattern),
                User.full_name.ilike(pattern),
            )
        )

    result = await db.execute(stmt)
    return result.scalar_one()


async def list_users(
    db: AsyncSession,
    *,
    offset: int,
    limit: int,
    role_name: str | None = None,
    is_active: bool | None = None,
    search: str | None = None,
) -> list[User]:
    stmt = select(User).order_by(User.id.desc())

    if role_name is not None:
        stmt = stmt.join(Role, User.role_id == Role.id).where(Role.name == role_name)
    if is_active is not None:
        stmt = stmt.where(User.is_active.is_(is_active))
    if search:
        pattern = f"%{search}%"
        stmt = stmt.where(
            or_(
                User.username.ilike(pattern),
                User.email.ilike(pattern),
                User.phone_number.ilike(pattern),
                User.full_name.ilike(pattern),
            )
        )

    stmt = stmt.offset(offset).limit(limit)
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def list_all_roles(db: AsyncSession) -> list[Role]:
    """Fetch every role once. Caller maps role_id → name in Python."""
    result = await db.execute(select(Role))
    return list(result.scalars().all())


# ---------------------------------------------------------------------------
# Users — read (single)
# ---------------------------------------------------------------------------

async def get_user_by_id(db: AsyncSession, user_id: int) -> User | None:
    return await db.get(User, user_id)


async def get_role_by_id(db: AsyncSession, role_id: int) -> Role | None:
    return await db.get(Role, role_id)


# ---------------------------------------------------------------------------
# Users — write
# ---------------------------------------------------------------------------

async def create_user(
    db: AsyncSession,
    *,
    username: str,
    password_hash: str,
    role_id: int,
    email: str | None = None,
    phone_number: str | None = None,
    full_name: str | None = None,
    student_number: str | None = None,
) -> User:
    user = User(
        username=username,
        password_hash=password_hash,
        role_id=role_id,
        email=email,
        phone_number=phone_number,
        full_name=full_name,
        student_number=student_number,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


async def update_user_fields(
    db: AsyncSession,
    user: User,
    *,
    fields: dict,
) -> User:
    """Apply only the fields in `fields` to `user`, then commit."""
    for key, value in fields.items():
        setattr(user, key, value)
    await db.commit()
    await db.refresh(user)
    return user

async def deactivate_user_atomic(
    db: AsyncSession, user_id: int
) -> User | None:
    """Flip is_active to False iff currently active. Returns the row, or None if already inactive."""
    result = await db.execute(
        update(User)
        .where(User.id == user_id, User.is_active.is_(True))
        .values(is_active=False)
        .returning(User)
    )
    return result.scalar_one_or_none()


async def activate_user_atomic(
    db: AsyncSession, user_id: int
) -> User | None:
    result = await db.execute(
        update(User)
        .where(User.id == user_id, User.is_active.is_(False))
        .values(is_active=True)
        .returning(User)
    )
    return result.scalar_one_or_none()

# ---------------------------------------------------------------------------
# Departments — read (all)
# ---------------------------------------------------------------------------

async def list_departments(db: AsyncSession) -> list[Department]:
    result = await db.execute(select(Department).order_by(Department.name.asc()))
    return list(result.scalars().all())


# ---------------------------------------------------------------------------
# Departments — read (single + members)
# ---------------------------------------------------------------------------

async def get_department_by_id(
    db: AsyncSession, department_id: int
) -> Department | None:
    return await db.get(Department, department_id)


async def list_department_member_ids(
    db: AsyncSession, department_id: int
) -> list[int]:
    """Return just the user_ids of members in a department."""
    result = await db.execute(
        select(DepartmentMember.user_id).where(
            DepartmentMember.department_id == department_id
        )
    )
    return list(result.scalars().all())


async def list_users_by_ids(
    db: AsyncSession, user_ids: list[int]
) -> list[User]:
    """Fetch multiple users in one query. Empty list -> returns []."""
    if not user_ids:
        return []
    result = await db.execute(
        select(User).where(User.id.in_(user_ids)).order_by(User.username.asc())
    )
    return list(result.scalars().all())


# ---------------------------------------------------------------------------
# Departments — lookup + write
# ---------------------------------------------------------------------------

async def get_department_by_name(
    db: AsyncSession, name: str
) -> Department | None:
    result = await db.execute(select(Department).where(Department.name == name))
    return result.scalar_one_or_none()


async def create_department(
    db: AsyncSession,
    *,
    name: str,
    description: str | None = None,
) -> Department:
    department = Department(name=name, description=description)
    db.add(department)
    await db.commit()
    await db.refresh(department)
    return department


async def update_department_fields(
    db: AsyncSession,
    department: Department,
    *,
    fields: dict,
) -> Department:
    for key, value in fields.items():
        setattr(department, key, value)
    await db.commit()
    await db.refresh(department)
    return department


# ---------------------------------------------------------------------------
# Departments — delete
# ---------------------------------------------------------------------------

async def delete_department(db: AsyncSession, department: Department) -> None:
    await db.delete(department)
    await db.flush()


# ---------------------------------------------------------------------------
# Department members — read + write
# ---------------------------------------------------------------------------

async def get_department_member(
    db: AsyncSession, department_id: int, user_id: int
) -> DepartmentMember | None:
    return await db.get(DepartmentMember, (department_id, user_id))


async def add_department_member(
    db: AsyncSession, department_id: int, user_id: int
) -> DepartmentMember:
    member = DepartmentMember(department_id=department_id, user_id=user_id)
    db.add(member)
    await db.commit()
    await db.refresh(member)
    return member


# ---------------------------------------------------------------------------
# Department members — delete + cascade
# ---------------------------------------------------------------------------

async def delete_department_member(
    db: AsyncSession, membership: DepartmentMember
) -> None:
    await db.delete(membership)


async def list_assigned_tickets_for_member(
    db: AsyncSession, department_id: int, user_id: int
) -> list[tuple[int, str]]:
    """
    Return (ticket_id, current_status) for active assignments in this
    department assigned to this user.
    """
    result = await db.execute(
        select(TicketAssignment.ticket_id, Ticket.status)
        .join(Ticket, Ticket.id == TicketAssignment.ticket_id)
        .where(
            TicketAssignment.department_id == department_id,
            TicketAssignment.assigned_to == user_id,
            TicketAssignment.ended_at.is_(None),
        )
    )
    return list(result.all())

# ---------------------------------------------------------------------------
# Tickets — read (single)
# ---------------------------------------------------------------------------

async def get_ticket_by_id(db: AsyncSession, ticket_id: int) -> Ticket | None:
    return await db.get(Ticket, ticket_id)

# ---------------------------------------------------------------------------
# Categories — read (all)
# ---------------------------------------------------------------------------

async def list_categories(db: AsyncSession) -> list[Category]:
    result = await db.execute(select(Category).order_by(Category.name.asc()))
    return list(result.scalars().all())

# ---------------------------------------------------------------------------
# Categories — lookup + write
# ---------------------------------------------------------------------------

async def get_category_by_name(db: AsyncSession, name: str) -> Category | None:
    result = await db.execute(select(Category).where(Category.name == name))
    return result.scalar_one_or_none()


async def create_category(
    db: AsyncSession,
    *,
    name: str,
    description: str | None = None,
) -> Category:
    category = Category(name=name, description=description)
    db.add(category)
    await db.commit()
    await db.refresh(category)
    return category

# ---------------------------------------------------------------------------
# Categories — read (single) + update
# ---------------------------------------------------------------------------

async def get_category_by_id(
    db: AsyncSession, category_id: int
) -> Category | None:
    return await db.get(Category, category_id)


async def update_category_fields(
    db: AsyncSession,
    category: Category,
    *,
    fields: dict,
) -> Category:
    for key, value in fields.items():
        setattr(category, key, value)
    await db.commit()
    await db.refresh(category)
    return category

# ---------------------------------------------------------------------------
# Categories — delete
# ---------------------------------------------------------------------------

async def count_tickets_in_category(
    db: AsyncSession, category_id: int
) -> int:
    """How many tickets reference this category."""
    result = await db.execute(
        select(func.count(Ticket.id)).where(Ticket.category_id == category_id)
    )
    return result.scalar_one()


async def delete_category(db: AsyncSession, category: Category) -> None:
    await db.delete(category)
    await db.flush()

# ---------------------------------------------------------------------------
# Tickets — read (admin)
# ---------------------------------------------------------------------------

async def get_assignment_by_ticket(
    db: AsyncSession, ticket_id: int
) -> TicketAssignment | None:
    result = await db.execute(
        select(TicketAssignment).where(TicketAssignment.ticket_id == ticket_id)
    )
    return result.scalar_one_or_none()


async def list_assignments_by_ticket_ids(
    db: AsyncSession, ticket_ids: list[int]
) -> list[TicketAssignment]:
    if not ticket_ids:
        return []
    result = await db.execute(
        select(TicketAssignment).where(TicketAssignment.ticket_id.in_(ticket_ids))
    )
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


async def count_assignments_for_department(
    db: AsyncSession, department_id: int
) -> int:
    """How many assignment rows reference this department (any ended_at)."""
    result = await db.execute(
        select(func.count(TicketAssignment.id)).where(
            TicketAssignment.department_id == department_id
        )
    )
    return result.scalar_one()


# ---------------------------------------------------------------------------
# Tickets — list (admin, all filters)
# ---------------------------------------------------------------------------

async def count_tickets_admin(
    db: AsyncSession,
    *,
    status: str | None = None,
    department_id: int | None = None,
    assigned_to: int | None = None,
    assigned: str | None = None,       # "none" | "any" | None
    category_id: int | None = None,
    creator_id: int | None = None,
    tracking_number: str | None = None,
) -> int:
    stmt = (
        select(func.count(Ticket.id))
        .select_from(Ticket)
        .outerjoin(TicketAssignment, TicketAssignment.ticket_id == Ticket.id)
    )

    if status is not None:
        stmt = stmt.where(Ticket.status == status)
    if department_id is not None:
        stmt = stmt.where(TicketAssignment.department_id == department_id)
    if assigned_to is not None:
        stmt = stmt.where(TicketAssignment.assigned_to == assigned_to)
    if assigned == "none":
        stmt = stmt.where(TicketAssignment.assigned_to.is_(None))
    elif assigned == "any":
        stmt = stmt.where(TicketAssignment.assigned_to.is_not(None))
    if category_id is not None:
        stmt = stmt.where(Ticket.category_id == category_id)
    if creator_id is not None:
        stmt = stmt.where(Ticket.creator_id == creator_id)
    if tracking_number is not None:
        stmt = stmt.where(Ticket.tracking_number == tracking_number)

    return (await db.execute(stmt)).scalar_one()


async def list_tickets_admin(
    db: AsyncSession,
    *,
    offset: int,
    limit: int,
    status: str | None = None,
    department_id: int | None = None,
    assigned_to: int | None = None,
    assigned: str | None = None,
    category_id: int | None = None,
    creator_id: int | None = None,
    tracking_number: str | None = None,
) -> list[Ticket]:
    stmt = (
        select(Ticket)
        .outerjoin(TicketAssignment, TicketAssignment.ticket_id == Ticket.id)
        .order_by(Ticket.id.desc())
    )

    if status is not None:
        stmt = stmt.where(Ticket.status == status)
    if department_id is not None:
        stmt = stmt.where(TicketAssignment.department_id == department_id)
    if assigned_to is not None:
        stmt = stmt.where(TicketAssignment.assigned_to == assigned_to)
    if assigned == "none":
        stmt = stmt.where(TicketAssignment.assigned_to.is_(None))
    elif assigned == "any":
        stmt = stmt.where(TicketAssignment.assigned_to.is_not(None))
    if category_id is not None:
        stmt = stmt.where(Ticket.category_id == category_id)
    if creator_id is not None:
        stmt = stmt.where(Ticket.creator_id == creator_id)
    if tracking_number is not None:
        stmt = stmt.where(Ticket.tracking_number == tracking_number)

    stmt = stmt.offset(offset).limit(limit)
    result = await db.execute(stmt)
    return list(result.scalars().unique().all())


# ---------------------------------------------------------------------------
# Tickets — locking (for admin write operations)
# ---------------------------------------------------------------------------

async def get_ticket_for_update(
    db: AsyncSession, ticket_id: int
) -> Ticket | None:
    result = await db.execute(
        select(Ticket)
        .where(Ticket.id == ticket_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return result.scalar_one_or_none()


# ---------------------------------------------------------------------------
# Assignments — write
# ---------------------------------------------------------------------------

async def create_assignment(
    db: AsyncSession,
    *,
    ticket_id: int,
    department_id: int,
    assigned_to: int | None = None,
    assigned_by: int | None = None,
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


# ---------------------------------------------------------------------------
# Status history — read + write
# ---------------------------------------------------------------------------

async def list_status_history(
    db: AsyncSession, ticket_id: int
) -> list[TicketStatusHistory]:
    result = await db.execute(
        select(TicketStatusHistory)
        .where(TicketStatusHistory.ticket_id == ticket_id)
        .order_by(TicketStatusHistory.changed_at.asc(), TicketStatusHistory.id.asc())
    )
    return list(result.scalars().all())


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

async def list_tickets_assigned_to_user(
    db: AsyncSession, user_id: int
) -> list[tuple[int, str]]:
    """(ticket_id, current_status) for tickets actively assigned to this user."""
    result = await db.execute(
        select(TicketAssignment.ticket_id, Ticket.status)
        .join(Ticket, Ticket.id == TicketAssignment.ticket_id)
        .where(
            TicketAssignment.assigned_to == user_id,
            TicketAssignment.ended_at.is_(None),
            Ticket.status != "resolved",
        )
    )
    return list(result.all())


# ---------------------------------------------------------------------------
# ADDITIONS
# ---------------------------------------------------------------------------

async def get_user_for_update(db: AsyncSession, user_id: int) -> User | None:
    result = await db.execute(
        select(User).where(User.id == user_id).with_for_update()
    )
    return result.scalar_one_or_none()


async def get_department_for_update(
    db: AsyncSession, department_id: int
) -> Department | None:
    result = await db.execute(
        select(Department).where(Department.id == department_id).with_for_update()
    )
    return result.scalar_one_or_none()


async def get_category_for_update(
    db: AsyncSession, category_id: int
) -> Category | None:
    result = await db.execute(
        select(Category).where(Category.id == category_id).with_for_update()
    )
    return result.scalar_one_or_none()

async def list_member_department_ids(
    db: AsyncSession, user_id: int
) -> list[int]:
    """Department ids this user is a member of."""
    result = await db.execute(
        select(DepartmentMember.department_id).where(
            DepartmentMember.user_id == user_id
        )
    )
    return list(result.scalars().all())


async def count_active_assignments_for_user(
    db: AsyncSession, user_id: int
) -> int:
    """How many active (not-ended, not-resolved) tickets this user is assigned to."""
    result = await db.execute(
        select(func.count(TicketAssignment.id))
        .join(Ticket, Ticket.id == TicketAssignment.ticket_id)
        .where(
            TicketAssignment.assigned_to == user_id,
            TicketAssignment.ended_at.is_(None),
            Ticket.status != "resolved",
        )
    )
    return result.scalar_one()