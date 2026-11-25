from datetime import datetime, timezone

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.modules.admin.models import Department, DepartmentMember, Category
from src.modules.auth.models import Role, User
from src.modules.operator.models import TicketAssignment
from src.modules.student.models import Ticket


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


async def set_user_active(
    db: AsyncSession, user: User, is_active: bool
) -> User:
    user.is_active = is_active
    await db.commit()
    await db.refresh(user)
    return user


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

async def list_assigned_tickets_in_department(
    db: AsyncSession, department_id: int
) -> list[tuple[int, str]]:
    """
    Return (ticket_id, current_status) for every ticket assigned to this department.
    Status is included so the caller can skip resolved tickets when resetting.
    """
    result = await db.execute(
        select(TicketAssignment.ticket_id, Ticket.status)
        .join(Ticket, Ticket.id == TicketAssignment.ticket_id)
        .where(TicketAssignment.department_id == department_id)
    )
    return list(result.all())


async def bulk_reset_tickets_to_registered(
    db: AsyncSession, ticket_ids: list[int]
) -> None:
    """Set status=registered and closed_at=NULL for the given ticket ids (excluding resolved)."""
    if not ticket_ids:
        return
    await db.execute(
        update(Ticket)
        .where(
            Ticket.id.in_(ticket_ids),
            Ticket.status != "resolved",
        )
        .values(status="registered", closed_at=None)
    )


async def delete_department(db: AsyncSession, department: Department) -> None:
    await db.delete(department)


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


async def delete_assignments_for_member(
    db: AsyncSession, department_id: int, user_id: int
) -> None:
    """Delete active assignment rows in this department for this user."""
    await db.execute(
        delete(TicketAssignment).where(
            TicketAssignment.department_id == department_id,
            TicketAssignment.assigned_to == user_id,
            TicketAssignment.ended_at.is_(None),
        )
    )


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
    await db.commit()