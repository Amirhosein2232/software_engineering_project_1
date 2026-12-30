import math

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.modules.admin import repository as repo
from src.modules.catalog import repository as catalog_repo
from src.modules.admin.validation import (
    AdminTicketListOut,
    AdminTicketOut,
    StatusHistoryItemOut,
    _AssigneeSummary,
    _CreatorSummary,
    AdminUserListOut,
    AdminUserOut,
    CategoryOut,
    DepartmentDetailOut,
    DepartmentOut,
)
from src.modules.tickets.models import TicketAssignment
from src.modules.tickets.models import Ticket
from src.shared import cache
from src.shared.security import hash_password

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
    user = await repo.get_user_for_update(db, user_id)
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

        # --- Role-change integrity check ---
        old_role = await repo.get_role_by_id(db, user.role_id)
        if old_role is not None and old_role.name == "operator" and new_role.name != "operator":
            # Operator leaving the operator role — must have no memberships
            # and no active ticket assignments.
            member_depts = await repo.list_member_department_ids(db, user_id)
            if member_depts:
                raise HTTPException(
                    409,
                    f"Cannot change role: user is still a member of "
                    f"{len(member_depts)} department(s). "
                    "Remove them from all departments first.",
                )

            active_tickets = await repo.count_active_assignments_for_user(
                db, user_id
            )
            if active_tickets:
                raise HTTPException(
                    409,
                    f"Cannot change role: user has {active_tickets} active "
                    "ticket assignment(s). Release or reassign them first.",
                )

    try:
        updated = await repo.update_user_fields(db, user, fields=payload_data)
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "Conflict: duplicate or invalid data")

    role = new_role or await repo.get_role_by_id(db, updated.role_id)
    if role is None:
        raise HTTPException(500, "Server misconfigured: role missing")

    await db.commit()

    await cache.delete(cache.user_key(updated.id))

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

    # 1. Existence + state check FIRST (avoids get_user_by_id after rollback).
    existing = await repo.get_user_by_id(db, target_user_id)
    if existing is None:
        raise HTTPException(404, "User not found")
    if not existing.is_active:
        raise HTTPException(409, "User is already deactivated")

    # 2. Atomic flip — proves we won the race against a concurrent deactivate.
    flipped = await repo.deactivate_user_atomic(db, target_user_id)
    if flipped is None:
        # Lost the race: someone else flipped it between step 1 and step 2.
        await db.rollback()
        raise HTTPException(409, "User is already deactivated")

    # 3. Release any tickets still assigned to this user.
    affected = await repo.list_tickets_assigned_to_user(db, target_user_id)
    username_label = flipped.username

    for ticket_id, old_status in affected:
        ticket = await repo.get_ticket_for_update(db, ticket_id)
        if ticket is None:
            continue

        assignment = await repo.get_assignment_by_ticket(db, ticket_id)
        if assignment is not None and assignment.assigned_to == target_user_id:
            assignment.assigned_to = None
            assignment.assigned_by = None

        ticket.status = "registered"
        ticket.closed_at = None

        await repo.insert_status_history(
            db,
            ticket_id=ticket_id,
            changed_by=acting_user_id,
            old_status=old_status,
            new_status="registered",
            note=f"Operator '{username_label}' deactivated; ticket returned to queue",
        )

    # 4. Revoke sessions in the same transaction.
    await repo.revoke_all_user_refresh_tokens(db, target_user_id)

    # 5. Commit everything atomically.
    await db.commit()

    await cache.delete(cache.user_key(target_user_id))


async def activate_user_service(
    db: AsyncSession, user_id: int
) -> AdminUserOut:
    flipped = await repo.activate_user_atomic(db, user_id)
    if flipped is None:
        # Could be "not found" or "already active" — distinguish
        user = await repo.get_user_by_id(db, user_id)
        if user is None:
            raise HTTPException(404, "User not found")
        raise HTTPException(409, "User is already active")

    role = await repo.get_role_by_id(db, flipped.role_id)
    if role is None:
        raise HTTPException(500, "Server misconfigured: role missing")

    await db.commit()

    await cache.delete(cache.user_key(user_id))

    return AdminUserOut(
        id=flipped.id,
        username=flipped.username,
        email=flipped.email,
        phone_number=flipped.phone_number,
        full_name=flipped.full_name,
        student_number=flipped.student_number,
        role_id=flipped.role_id,
        role_name=role.name,
        is_active=flipped.is_active,
        created_at=flipped.created_at,
    )


# ---------------------------------------------------------------------------
# ADMIN : DEPARTMENTS - CRUD
# ---------------------------------------------------------------------------

async def list_departments_service(db: AsyncSession) -> list[DepartmentOut]:
    departments = await catalog_repo.list_departments(db)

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

    await cache.delete(cache.departments_all_key())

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
    department = await repo.get_department_for_update(db, department_id)
    if department is None:
        raise HTTPException(404, "Department not found")

    if "name" in payload_data and payload_data["name"] is None:
        raise HTTPException(422, "`name` cannot be set to null")

    if "name" in payload_data:
        new_name = payload_data["name"]
        if new_name != department.name:
            existing = await repo.get_department_by_name(db, new_name)
            if existing is not None and existing.id != department_id:
                raise HTTPException(409, "A department with this name already exists")

    if not payload_data:
        return DepartmentOut(
            id=department.id,
            name=department.name,
            description=department.description,
        )

    try:
        updated = await repo.update_department_fields(db, department, fields=payload_data)
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "A department with this name already exists")

    await db.commit()

    await cache.delete(cache.departments_all_key())

    return DepartmentOut(
        id=updated.id,
        name=updated.name,
        description=updated.description,
    )


async def delete_department_service(db: AsyncSession, department_id: int) -> None:
    department = await repo.get_department_for_update(db, department_id)
    if department is None:
        raise HTTPException(404, "Department not found")

    assignment_count = await repo.count_assignments_for_department(db, department_id)
    if assignment_count > 0:
        raise HTTPException(
            409,
            f"Cannot delete department: {assignment_count} ticket(s) are routed to it. "
            "Re-route or delete those tickets first.",
        )

    await repo.delete_department(db, department)
    await db.commit()

    await cache.delete(cache.departments_all_key())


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
    *,
    acting_admin_id: int,
) -> None:
    membership = await repo.get_department_member(db, department_id, user_id)
    if membership is None:
        raise HTTPException(404, "Membership not found")

    target = await repo.get_user_by_id(db, user_id)
    target_label = target.username if target else f"user {user_id}"

    affected = await repo.list_assigned_tickets_for_member(
        db, department_id, user_id
    )

    for ticket_id, old_status in affected:
        if old_status == "resolved":
            continue
        ticket = await repo.get_ticket_by_id(db, ticket_id)
        if ticket is None:
            continue

        # Clear the operator, keep the assignment row intact (one row per ticket).
        assignment = await repo.get_assignment_by_ticket(db, ticket_id)
        if assignment is not None and assignment.assigned_to == user_id:
            assignment.assigned_to = None
            assignment.assigned_by = None

        ticket.status = "registered"
        ticket.closed_at = None

        await repo.insert_status_history(
            db,
            ticket_id=ticket_id,
            changed_by=acting_admin_id,
            old_status=old_status,
            new_status="registered",
            note=(
                f"Operator '{target_label}' removed from department; "
                "ticket returned to queue"
            ),
        )

    await repo.delete_department_member(db, membership)
    await db.commit()

# ---------------------------------------------------------------------------
# ADMIN : CATEGORY - CRUD
# ---------------------------------------------------------------------------

async def list_categories_service(db: AsyncSession) -> list[CategoryOut]:
    categories = await catalog_repo.list_categories(db)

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

    await cache.delete(cache.categories_all_key())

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
    category = await repo.get_category_for_update(db, category_id)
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
        updated = await repo.update_category_fields(db, category, fields=payload_data)
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "A category with this name already exists")

    await db.commit()

    await cache.delete(cache.categories_all_key())

    return CategoryOut(
        id=updated.id,
        name=updated.name,
        description=updated.description,
    )

async def delete_category_service(db: AsyncSession, category_id: int) -> None:
    category = await repo.get_category_for_update(db, category_id)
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
    await db.commit()

    await cache.delete(cache.categories_all_key())

# ---------------------------------------------------------------------------
# ADMIN : TICKETS
# ---------------------------------------------------------------------------

def _build_admin_ticket_out(
    ticket: Ticket,
    *,
    assignment: TicketAssignment | None,
    creator,
    category_name: str | None,
    assigned_user,
    department_name: str | None,
) -> AdminTicketOut:
    return AdminTicketOut(
        id=ticket.id,
        tracking_number=ticket.tracking_number,
        title=ticket.title,
        description=ticket.description,
        status=ticket.status,
        category_id=ticket.category_id,
        category_name=category_name,
        creator=(
        _CreatorSummary(
            id=creator.id,
            username=creator.username,
            full_name=creator.full_name,
            student_number=creator.student_number,
        )
        if creator
        else _CreatorSummary(
            id=0,
            username="unknown",
            full_name=None,
            student_number=None,
        )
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
        department_name=department_name,
        created_at=ticket.created_at,
        updated_at=ticket.updated_at,
        closed_at=ticket.closed_at,
    )


async def _build_admin_ticket_out_single(
    db: AsyncSession, ticket: Ticket
) -> AdminTicketOut:
    assignment = await repo.get_assignment_by_ticket(db, ticket.id)

    creator = None
    if ticket.creator_id:
        users = await repo.list_users_by_ids(db, [ticket.creator_id])
        creator = users[0] if users else None

    assigned_user = None
    if assignment and assignment.assigned_to:
        users = await repo.list_users_by_ids(db, [assignment.assigned_to])
        assigned_user = users[0] if users else None

    category_name = None
    if ticket.category_id:
        cats = await repo.list_categories_by_ids(db, [ticket.category_id])
        category_name = cats[0].name if cats else None

    department_name = None
    if assignment and assignment.department_id:
        depts = await repo.list_departments_by_ids(db, [assignment.department_id])
        department_name = depts[0].name if depts else None

    return _build_admin_ticket_out(
        ticket,
        assignment=assignment,
        creator=creator,
        category_name=category_name,
        assigned_user=assigned_user,
        department_name=department_name,
    )


async def list_tickets_service(
    db: AsyncSession,
    *,
    page: int,
    size: int,
    status: str | None = None,
    department_id: int | None = None,
    assigned_to: int | None = None,
    assigned: str | None = None,
    category_id: int | None = None,
    creator_id: int | None = None,
    tracking_number: str | None = None,
) -> AdminTicketListOut:
    offset = (page - 1) * size

    total = await repo.count_tickets_admin(
        db,
        status=status,
        department_id=department_id,
        assigned_to=assigned_to,
        assigned=assigned,
        category_id=category_id,
        creator_id=creator_id,
        tracking_number=tracking_number,
    )
    tickets = await repo.list_tickets_admin(
        db,
        offset=offset,
        limit=size,
        status=status,
        department_id=department_id,
        assigned_to=assigned_to,
        assigned=assigned,
        category_id=category_id,
        creator_id=creator_id,
        tracking_number=tracking_number,
    )

    # Batch lookups — no N+1
    ticket_ids = [t.id for t in tickets]
    assignments = await repo.list_assignments_by_ticket_ids(db, ticket_ids)
    assignments_by_ticket = {a.ticket_id: a for a in assignments}

    user_ids: set[int] = set()
    category_ids: set[int] = set()
    department_ids: set[int] = set()
    for t in tickets:
        if t.creator_id:
            user_ids.add(t.creator_id)
        a = assignments_by_ticket.get(t.id)
        if a:
            if a.assigned_to:
                user_ids.add(a.assigned_to)
            if a.department_id:
                department_ids.add(a.department_id)
        if t.category_id:
            category_ids.add(t.category_id)

    users = await repo.list_users_by_ids(db, list(user_ids))
    users_by_id = {u.id: u for u in users}
    categories = await repo.list_categories_by_ids(db, list(category_ids))
    categories_by_id = {c.id: c for c in categories}
    departments = await repo.list_departments_by_ids(db, list(department_ids))
    departments_by_id = {d.id: d for d in departments}

    items = [
        _build_admin_ticket_out(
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
            department_name=(
                departments_by_id[assignments_by_ticket[t.id].department_id].name
                if t.id in assignments_by_ticket
                and assignments_by_ticket[t.id].department_id
                and assignments_by_ticket[t.id].department_id in departments_by_id
                else None
            ),
        )
        for t in tickets
    ]

    pages = math.ceil(total / size) if total > 0 else 0

    return AdminTicketListOut(
        items=items,
        total=total,
        page=page,
        size=size,
        pages=pages,
    )


async def get_ticket_service(db: AsyncSession, ticket_id: int) -> AdminTicketOut:
    ticket = await repo.get_ticket_by_id(db, ticket_id)
    if ticket is None:
        raise HTTPException(404, "Ticket not found")
    return await _build_admin_ticket_out_single(db, ticket)


async def assign_ticket_department_service(
    db: AsyncSession,
    *,
    ticket_id: int,
    department_id: int,
    admin_user_id: int,
) -> AdminTicketOut:
    department = await repo.get_department_by_id(db, department_id)
    if department is None:
        raise HTTPException(404, "Department not found")

    ticket = await repo.get_ticket_for_update(db, ticket_id)
    if ticket is None:
        raise HTTPException(404, "Ticket not found")

    if ticket.status == "resolved":
        raise HTTPException(409, "Cannot route a resolved ticket. Reopen it first.")

    assignment = await repo.get_assignment_by_ticket(db, ticket_id)

    if assignment is None:
        await repo.create_assignment(
            db,
            ticket_id=ticket_id,
            department_id=department_id,
            assigned_to=None,
            assigned_by=admin_user_id,
            note=f"Routed to department '{department.name}' by admin",
        )
    else:
        if assignment.ended_at is not None:
            raise HTTPException(409, "Assignment is ended. Reopen the ticket before re-routing.")
        if assignment.assigned_to is not None:
            raise HTTPException(409, "Ticket is currently assigned to an operator. Force-release it first.")
        assignment.department_id = department_id
        assignment.assigned_by = admin_user_id

    await db.commit()
    await db.refresh(ticket)
    return await _build_admin_ticket_out_single(db, ticket)


async def assign_ticket_operator_service(
    db: AsyncSession,
    *,
    ticket_id: int,
    operator_id: int,
    admin_user_id: int,
    note: str | None = None,
) -> AdminTicketOut:
    # 1. Load + validate operator
    operator = await repo.get_user_by_id(db, operator_id)
    if operator is None:
        raise HTTPException(404, "Operator not found")
    if not operator.is_active:
        raise HTTPException(400, "Cannot assign to a deactivated operator")

    operator_role = await repo.get_role_by_id(db, operator.role_id)
    if operator_role is None or operator_role.name != "operator":
        raise HTTPException(400, "User is not an operator")

    # 2. Lock + load ticket
    ticket = await repo.get_ticket_for_update(db, ticket_id)
    if ticket is None:
        raise HTTPException(404, "Ticket not found")

    if ticket.status == "resolved":
        raise HTTPException(
            409, "Cannot assign a resolved ticket. Reopen it first."
        )

    # 3. Load assignment + validate state
    assignment = await repo.get_assignment_by_ticket(db, ticket_id)
    if assignment is None or assignment.department_id is None:
        raise HTTPException(409, "Route the ticket to a department first")

    if assignment.ended_at is not None:
        raise HTTPException(
            409,
            "Assignment is ended. Reopen the ticket before assigning an operator.",
        )
    if assignment.assigned_to is not None:
        raise HTTPException(
            409,
            "Ticket is already assigned to an operator. Force-release it first.",
        )

    # 4. Validate department membership
    member = await repo.get_department_member(
        db, assignment.department_id, operator_id
    )
    if member is None:
        raise HTTPException(
            400, "Operator is not a member of the ticket's department"
        )

    # 5. Apply
    old_status = ticket.status
    assignment.assigned_to = operator_id
    assignment.assigned_by = admin_user_id
    if note:
        assignment.note = note

    ticket.status = "in_progress"
    ticket.closed_at = None

    await repo.insert_status_history(
        db,
        ticket_id=ticket_id,
        changed_by=admin_user_id,
        old_status=old_status,
        new_status="in_progress",
        note=note or f"Assigned to operator '{operator.username}' by admin",
    )

    await db.commit()
    await db.refresh(ticket)
    return await _build_admin_ticket_out_single(db, ticket)

async def force_release_ticket_service(
    db: AsyncSession,
    *,
    ticket_id: int,
    admin_user_id: int,
    note: str | None = None,
) -> AdminTicketOut:
    ticket = await repo.get_ticket_for_update(db, ticket_id)
    if ticket is None:
        raise HTTPException(404, "Ticket not found")

    if ticket.status == "resolved":
        raise HTTPException(409, "Cannot release a resolved ticket")

    assignment = await repo.get_assignment_by_ticket(db, ticket_id)
    if assignment is None or assignment.assigned_to is None:
        raise HTTPException(404, "Ticket has no active operator assignment")

    old_status = ticket.status
    assignment.assigned_to = None
    assignment.assigned_by = None

    ticket.status = "registered"
    ticket.closed_at = None

    await repo.insert_status_history(
        db,
        ticket_id=ticket_id,
        changed_by=admin_user_id,
        old_status=old_status,
        new_status="registered",
        note=note or "Force-released by admin",
    )

    await db.commit()
    await db.refresh(ticket)
    return await _build_admin_ticket_out_single(db, ticket)


async def reopen_ticket_service(
    db: AsyncSession,
    *,
    ticket_id: int,
    admin_user_id: int,
    note: str | None = None,
) -> AdminTicketOut:
    ticket = await repo.get_ticket_for_update(db, ticket_id)
    if ticket is None:
        raise HTTPException(404, "Ticket not found")

    if ticket.status != "resolved":
        raise HTTPException(400, "Ticket is not in 'resolved' state")

    assignment = await repo.get_assignment_by_ticket(db, ticket_id)
    if assignment is None or assignment.department_id is None:
        raise HTTPException(
            409,
            "Ticket has no department. Route it to a department before reopening.",
        )

    old_status = ticket.status

    # Clear ended_at so the assignment is "active" again
    assignment.ended_at = None
    # Clear the operator — ticket goes back to the department queue
    assignment.assigned_to = None
    assignment.assigned_by = None

    ticket.status = "registered"
    ticket.closed_at = None

    await repo.insert_status_history(
        db,
        ticket_id=ticket_id,
        changed_by=admin_user_id,
        old_status=old_status,
        new_status="registered",
        note=note or "Reopened by admin; returned to department queue",
    )

    await db.commit()
    await db.refresh(ticket)
    return await _build_admin_ticket_out_single(db, ticket)


async def get_ticket_history_service(
    db: AsyncSession, ticket_id: int
) -> list[StatusHistoryItemOut]:
    ticket = await repo.get_ticket_by_id(db, ticket_id)
    if ticket is None:
        raise HTTPException(404, "Ticket not found")

    history = await repo.list_status_history(db, ticket_id)
    return [
        StatusHistoryItemOut(
            id=h.id,
            old_status=h.old_status,
            new_status=h.new_status,
            changed_by_id=h.changed_by,
            changed_at=h.changed_at,
            note=h.note,
        )
        for h in history
    ]