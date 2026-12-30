"""Catalog repository — categories and departments.

Read paths for the full lists are Redis-cached (see ``src.shared.cache``).
On a cache miss the DB rows are converted to plain dicts and stored; on a
hit the dicts are rebuilt into detached ORM instances so callers can keep
using attribute access. Only scalar columns are populated on those
detached instances — no relationships.

Write helpers here do NOT invalidate the cache; that is the caller's job
(``src.modules.admin.service``) so the invalidation happens after commit.
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.modules.catalog.models import Category, Department, DepartmentMember
from src.shared import cache


CATALOG_TTL_SECONDS = 600


def _category_to_dict(c: Category) -> dict:
    return {"id": c.id, "name": c.name, "description": c.description}


def _department_to_dict(d: Department) -> dict:
    return {"id": d.id, "name": d.name, "description": d.description}


def _category_from_dict(d: dict) -> Category:
    return Category(id=d["id"], name=d["name"], description=d.get("description"))


def _department_from_dict(d: dict) -> Department:
    return Department(
        id=d["id"], name=d["name"], description=d.get("description")
    )


# ---------------------------------------------------------------------------
# Categories — read
# ---------------------------------------------------------------------------


async def list_categories(db: AsyncSession) -> list[Category]:
    """All categories, ordered by name. Redis-cached."""
    cached = await cache.get_json(cache.categories_all_key())
    if cached is not None:
        return [_category_from_dict(d) for d in cached]

    result = await db.execute(select(Category).order_by(Category.name.asc()))
    categories = list(result.scalars().all())
    await cache.set_json(
        cache.categories_all_key(),
        [_category_to_dict(c) for c in categories],
        CATALOG_TTL_SECONDS,
    )
    return categories


async def get_category_by_id(
    db: AsyncSession, category_id: int
) -> Category | None:
    return await db.get(Category, category_id)


async def get_category_by_name(db: AsyncSession, name: str) -> Category | None:
    result = await db.execute(select(Category).where(Category.name == name))
    return result.scalar_one_or_none()


# ---------------------------------------------------------------------------
# Categories — write
# ---------------------------------------------------------------------------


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


async def delete_category(db: AsyncSession, category: Category) -> None:
    await db.delete(category)
    await db.flush()


# ---------------------------------------------------------------------------
# Departments — read
# ---------------------------------------------------------------------------


async def list_departments(db: AsyncSession) -> list[Department]:
    """All departments, ordered by name. Redis-cached."""
    cached = await cache.get_json(cache.departments_all_key())
    if cached is not None:
        return [_department_from_dict(d) for d in cached]

    result = await db.execute(select(Department).order_by(Department.name.asc()))
    departments = list(result.scalars().all())
    await cache.set_json(
        cache.departments_all_key(),
        [_department_to_dict(d) for d in departments],
        CATALOG_TTL_SECONDS,
    )
    return departments


async def get_department_by_id(
    db: AsyncSession, department_id: int
) -> Department | None:
    return await db.get(Department, department_id)


async def get_department_by_name(
    db: AsyncSession, name: str
) -> Department | None:
    result = await db.execute(select(Department).where(Department.name == name))
    return result.scalar_one_or_none()


# ---------------------------------------------------------------------------
# Departments — write
# ---------------------------------------------------------------------------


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


async def delete_department_member(
    db: AsyncSession, membership: DepartmentMember
) -> None:
    await db.delete(membership)