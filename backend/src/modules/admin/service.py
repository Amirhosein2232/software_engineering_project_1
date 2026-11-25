import math

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.modules.admin import repository as repo
from src.modules.admin.validation import (
    AdminUserListOut,
    AdminUserOut,
    CategoryOut,
    DepartmentDetailOut,
    DepartmentOut,
)
from src.modules.operator.models import TicketStatusHistory
from src.modules.student.models import Ticket
from src.shared.security import hash_password
from src.shared.ticket_status import transition_status


# ---------------------------------------------------------------------------
# ADMIN : USERS
# ---------------------------------------------------------------------------

async def list_users_service(
    db: AsyncSession,
    *,
    page: int,
    size: int,
    role: str | None = None,
    is_active: bool | None = None,
    search: str | None = None,
) -> AdminUserListOut:
    offset = (page - 1) * size

    total = await repo.count_users(
        db, role_name=role, is_active=is_active, search=search
    )
    users = await repo.list_users(
        db,
        offset=offset,
        limit=size,
        role_name=role,
        is_active=is_active,
        search=search,
    )

    roles = await repo.list_all_roles(db)
    role_names = {r.id: r.name for r in roles}

    items = [
        AdminUserOut(
            id=u.id,
            username=u.username,
            email=u.email,
            phone_number=u.phone_number,
            full_name=u.full_name,
            student_number=u.student_number,
            role_id=u.role_id,
            role_name=role_names.get(u.role_id, "unknown"),
            is_active=u.is_active,
            created_at=u.created_at,
        )
        for u in users
    ]

    pages = math.ceil(total / size) if total > 0 else 0

    return AdminUserListOut(
        items=items,
        total=total,
        page=page,
        size=size,
        pages=pages,
    )


async def get_user_service(db: AsyncSession, user_id: int) -> AdminUserOut:
    user = await repo.get_user_by_id(db, user_id)
    if user is None:
        raise HTTPException(404, "User not found")

    role = await repo.get_role_by_id(db, user.role_id)
    if role is None:
        raise HTTPException(500, "Server misconfigured: role missing")

    return AdminUserOut(
        id=user.id,
        username=user.username,
        email=user.email,
        phone_number=user.phone_number,
        full_name=user.full_name,
        student_number=user.student_number,
        role_id=user.role_id,
        role_name=role.name,
        is_active=user.is_active,
        created_at=user.created_at,
    )


async def create_user_service(
    db: AsyncSession,
    *,
    username: str,
    password: str,
    role_id: int,
    email: str | None = None,
    phone_number: str | None = None,
    full_name: str | None = None,
    student_number: str | None = None,
) -> AdminUserOut:
    role = await repo.get_role_by_id(db, role_id)
    if role is None:
        raise HTTPException(404, "Role not found")

    if await repo.get_user_by_username(db, username):
        raise HTTPException(409, "Username already taken")
    if email and await repo.get_user_by_email(db, email):
        raise HTTPException(409, "Email already registered")
    if phone_number and await repo.get_user_by_phone(db, phone_number):
        raise HTTPException(409, "Phone already registered")
    if student_number and await repo.get_user_by_student_number(db, student_number):
        raise HTTPException(409, "Student number already registered")

    try:
        created = await repo.create_user(
            db,
            username=username,
            password_hash=hash_password(password),
            role_id=role_id,
            email=email,
            phone_number=phone_number,
            full_name=full_name,
            student_number=student_number,
        )
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "Conflict: duplicate user data")

    return AdminUserOut(
        id=created.id,
        username=created.username,
        email=created.email,
        phone_number=created.phone_number,
        full_name=created.full_name,
        student_number=created.student_number,
        role_id=created.role_id,
        role_name=role.name,
        is_active=created.is_active,
        created_at=created.created_at,
    )


async def update_user_service(
    db: AsyncSession,
    user_id: int,
    *,
    payload_data: dict,
) -> AdminUserOut:
    user = await repo.get_user_by_id(db, user_id)
    if user is None:
        raise HTTPException(404, "User not found")

    for required_field in ("email", "phone_number", "role_id"):
        if required_field in payload_data and payload_data[required_field] is None:
            raise HTTPException(422, f"`{required_field}` cannot be set to null")

    if "email" in payload_data:
        existing = await repo.get_user_by_email(db, payload_data["email"])
        if existing is not None and existing.id != user_id:
            raise HTTPException(409, "Email already registered")

    if "phone_number" in payload_data:
        existing = await repo.get_user_by_phone(db, payload_data["phone_number"])
        if existing is not None and existing.id != user_id:
            raise HTTPException(409, "Phone already registered")

    if "student_number" in payload_data and payload_data["student_number"] is not None:
        existing = await repo.get_user_by_student_number(
            db, payload_data["student_number"]
        )
        if existing is not None and existing.id != user_id:
            raise HTTPException(409, "Student number already registered")

    new_role = None
    if "role_id" in payload_data:
        new_role = await repo.get_role_by_id(db, payload_data["role_id"])
        if new_role is None:
            raise HTTPException(404, "Role not found")

    try:
        updated = await repo.update_user_fields(db, user, fields=payload_data)
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "Conflict: duplicate or invalid data")

    role = new_role or await repo.get_role_by_id(db, updated.role_id)
    if role is None:
        raise HTTPException(500, "Server misconfigured: role missing")

    return AdminUserOut(
        id=updated.id,
        username=updated.username,
        email=updated.email,
        phone_number=updated.phone_number,
        full_name=updated.full_name,
        student_number=updated.student_number,
        role_id=updated.role_id,
        role_name=role.name,
        is_active=updated.is_active,
        created_at=updated.created_at,
    )


async def deactivate_user_service(
    db: AsyncSession, *, target_user_id: int, acting_user_id: int
) -> None:
    if target_user_id == acting_user_id:
        raise HTTPException(400, "You cannot deactivate your own account")

    user = await repo.get_user_by_id(db, target_user_id)
    if user is None:
        raise HTTPException(404, "User not found")
    if not user.is_active:
        raise HTTPException(409, "User is already deactivated")

    await repo.set_user_active(db, user, is_active=False)


async def activate_user_service(db: AsyncSession, user_id: int) -> AdminUserOut:
    user = await repo.get_user_by_id(db, user_id)
    if user is None:
        raise HTTPException(404, "User not found")
    if user.is_active:
        raise HTTPException(409, "User is already active")

    updated = await repo.set_user_active(db, user, is_active=True)

    role = await repo.get_role_by_id(db, updated.role_id)
    if role is None:
        raise HTTPException(500, "Server misconfigured: role missing")

    return AdminUserOut(
        id=updated.id,
        username=updated.username,
        email=updated.email,
        phone_number=updated.phone_number,
        full_name=updated.full_name,
        student_number=updated.student_number,
        role_id=updated.role_id,
        role_name=role.name,
        is_active=updated.is_active,
        created_at=updated.created_at,
    )


# ---------------------------------------------------------------------------
# ADMIN : DEPARTMENTS - CRUD
# ---------------------------------------------------------------------------

async def list_departments_service(db: AsyncSession) -> list[DepartmentOut]:
    departments = await repo.list_departments(db)

    return [
        DepartmentOut(
            id=d.id,
            name=d.name,
            description=d.description,
        )
        for d in departments
    ]


async def get_department_service(
    db: AsyncSession, department_id: int
) -> DepartmentDetailOut:
    department = await repo.get_department_by_id(db, department_id)
    if department is None:
        raise HTTPException(404, "Department not found")

    member_ids = await repo.list_department_member_ids(db, department_id)
    members = await repo.list_users_by_ids(db, member_ids)

    roles = await repo.list_all_roles(db)
    role_names = {r.id: r.name for r in roles}

    member_items = [
        AdminUserOut(
            id=u.id,
            username=u.username,
            email=u.email,
            phone_number=u.phone_number,
            full_name=u.full_name,
            student_number=u.student_number,
            role_id=u.role_id,
            role_name=role_names.get(u.role_id, "unknown"),
            is_active=u.is_active,
            created_at=u.created_at,
        )
        for u in members
    ]

    return DepartmentDetailOut(
        id=department.id,
        name=department.name,
        description=department.description,
        members=member_items,
    )


async def create_department_service(
    db: AsyncSession,
    *,
    name: str,
    description: str | None = None,
) -> DepartmentOut:
    if await repo.get_department_by_name(db, name):
        raise HTTPException(409, "A department with this name already exists")

    try:
        created = await repo.create_department(db, name=name, description=description)
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "A department with this name already exists")

    return DepartmentOut(
        id=created.id,
        name=created.name,
        description=created.description,
    )


async def update_department_service(
    db: AsyncSession,
    department_id: int,
    *,
    payload_data: dict,
) -> DepartmentOut:
    department = await repo.get_department_by_id(db, department_id)
    if department is None:
        raise HTTPException(404, "Department not found")

    if "name" in payload_data:
        new_name = payload_data["name"]
        if new_name != department.name:
            existing = await repo.get_department_by_name(db, new_name)
            if existing is not None and existing.id != department_id:
                raise HTTPException(
                    409, "A department with this name already exists"
                )

    if not payload_data:
        return DepartmentOut(
            id=department.id,
            name=department.name,
            description=department.description,
        )

    try:
        updated = await repo.update_department_fields(
            db, department, fields=payload_data
        )
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "A department with this name already exists")

    return DepartmentOut(
        id=updated.id,
        name=updated.name,
        description=updated.description,
    )


async def delete_department_service(db: AsyncSession, department_id: int) -> None:
    department = await repo.get_department_by_id(db, department_id)
    if department is None:
        raise HTTPException(404, "Department not found")

    affected = await repo.list_assigned_tickets_in_department(db, department_id)

    reset_ids = [tid for tid, status in affected if status != "resolved"]
    await repo.bulk_reset_tickets_to_registered(db, reset_ids)

    for ticket_id, old_status in affected:
        if old_status == "resolved":
            continue
        db.add(
            TicketStatusHistory(
                ticket_id=ticket_id,
                changed_by=None,
                old_status=old_status,
                new_status="registered",
                note=f"Department '{department.name}' deleted; ticket returned to queue",
            )
        )

    await repo.delete_department(db, department)
    await db.commit()


async def add_department_member_service(
    db: AsyncSession,
    department_id: int,
    user_id: int,
) -> None:
    department = await repo.get_department_by_id(db, department_id)
    if department is None:
        raise HTTPException(404, "Department not found")

    target = await repo.get_user_by_id(db, user_id)
    if target is None:
        raise HTTPException(404, "User not found")

    # Only operators can be department members
    target_role = await repo.get_role_by_id(db, target.role_id)
    if target_role is None or target_role.name != "operator":
        raise HTTPException(
            400,
            "Only users with the 'operator' role can be added to a department",
        )

    existing = await repo.get_department_member(db, department_id, user_id)
    if existing is not None:
        raise HTTPException(409, "User is already a member of this department")

    try:
        await repo.add_department_member(db, department_id, user_id)
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "User is already a member of this department")


async def remove_department_member_service(
    db: AsyncSession,
    department_id: int,
    user_id: int,
) -> None:
    membership = await repo.get_department_member(db, department_id, user_id)
    if membership is None:
        raise HTTPException(404, "Membership not found")

    target = await repo.get_user_by_id(db, user_id)
    target_label = target.username if target else f"user {user_id}"

    affected = await repo.list_assigned_tickets_for_member(
        db, department_id, user_id
    )

    await repo.delete_assignments_for_member(db, department_id, user_id)

    for ticket_id, old_status in affected:
        if old_status == "resolved":
            continue
        ticket = await repo.get_ticket_by_id(db, ticket_id)
        if ticket is not None:
            await transition_status(
                db,
                ticket,
                "registered",
                changed_by=None,
                note=(
                    f"Operator '{target_label}' removed from department; "
                    "ticket returned to queue"
                ),
            )
            ticket.closed_at = None

    await repo.delete_department_member(db, membership)
    await db.commit()

# ---------------------------------------------------------------------------
# ADMIN : CATEGORY - CRUD
# ---------------------------------------------------------------------------

async def list_categories_service(db: AsyncSession) -> list[CategoryOut]:
    categories = await repo.list_categories(db)

    return [
        CategoryOut(
            id=c.id,
            name=c.name,
            description=c.description,
        )
        for c in categories
    ]

async def create_category_service(
    db: AsyncSession,
    *,
    name: str,
    description: str | None = None,
) -> CategoryOut:
    if await repo.get_category_by_name(db, name):
        raise HTTPException(409, "A category with this name already exists")

    try:
        created = await repo.create_category(db, name=name, description=description)
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "A category with this name already exists")

    return CategoryOut(
        id=created.id,
        name=created.name,
        description=created.description,
    )

async def update_category_service(
    db: AsyncSession,
    category_id: int,
    *,
    payload_data: dict,
) -> CategoryOut:
    category = await repo.get_category_by_id(db, category_id)
    if category is None:
        raise HTTPException(404, "Category not found")

    if "name" in payload_data and payload_data["name"] is None:
        raise HTTPException(422, "`name` cannot be set to null")

    if "name" in payload_data:
        new_name = payload_data["name"]
        if new_name != category.name:
            existing = await repo.get_category_by_name(db, new_name)
            if existing is not None and existing.id != category_id:
                raise HTTPException(
                    409, "A category with this name already exists"
                )

    if not payload_data:
        return CategoryOut(
            id=category.id,
            name=category.name,
            description=category.description,
        )

    try:
        updated = await repo.update_category_fields(
            db, category, fields=payload_data
        )
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "A category with this name already exists")

    return CategoryOut(
        id=updated.id,
        name=updated.name,
        description=updated.description,
    )

async def delete_category_service(db: AsyncSession, category_id: int) -> None:
    category = await repo.get_category_by_id(db, category_id)
    if category is None:
        raise HTTPException(404, "Category not found")

    ticket_count = await repo.count_tickets_in_category(db, category_id)
    if ticket_count > 0:
        raise HTTPException(
            409,
            f"Cannot delete category: {ticket_count} ticket(s) reference it. "
            "Reassign them to another category first.",
        )

    await repo.delete_category(db, category)