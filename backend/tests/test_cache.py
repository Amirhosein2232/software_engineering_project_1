"""Cache module: verify Redis hit/miss and invalidation on writes."""

import pytest
from sqlalchemy import text

from src.modules.auth.models import User
from src.shared.cache import categories_all_key, departments_all_key, user_key
from src.shared.redis_client import redis_client
from src.shared.security import hash_password
from tests.conftest import _auth


@pytest.mark.asyncio
async def test_admin_categories_read_populates_cache(client, admin):
    """GET /api/admin/categories → catalog.list_categories → populates cache."""
    r = await client.get("/api/admin/categories", headers=_auth(admin["token"]))
    assert r.status_code == 200
    assert await redis_client.exists(categories_all_key()) == 1


@pytest.mark.asyncio
async def test_cache_keys_deleted_on_category_department_and_user_mutations(
    client, db_session, student, operator, category, department
):
    # Seed an admin user for write operations
    admin_role_id = (
        await db_session.execute(text("SELECT id FROM roles WHERE name = 'admin'"))
    ).scalar_one()
    admin_user = User(
        username="cache_admin",
        email="cache_admin@example.com",
        password_hash=hash_password("AdminPass1234"),
        role_id=admin_role_id,
        is_active=True,
    )
    db_session.add(admin_user)
    await db_session.flush()
    login = await client.post(
        "/api/auth/login",
        json={"username": "cache_admin", "password": "AdminPass1234"},
    )
    admin_token = login.json()["access_token"]

    # Prime category cache via student endpoint
    cat_res = await client.get(
        "/api/student/categories", headers=_auth(student["token"])
    )
    assert cat_res.status_code == 200
    assert await redis_client.exists(categories_all_key()) == 1

    # Admin creates category -> invalidates cache
    created_cat = await client.post(
        "/api/admin/categories",
        json={"name": "CacheTestCat", "description": "Temp"},
        headers=_auth(admin_token),
    )
    assert created_cat.status_code == 201
    assert await redis_client.exists(categories_all_key()) == 0

    # Prime department cache via ADMIN endpoint — this is the one that calls
    # catalog.list_departments (the cached full-list read). The operator
    # endpoint is membership-scoped and does NOT touch the cache.
    dept_res = await client.get(
        "/api/admin/departments", headers=_auth(admin_token)
    )
    assert dept_res.status_code == 200
    assert await redis_client.exists(departments_all_key()) == 1

    # Admin updates department -> invalidates cache
    upd_dept = await client.patch(
        f"/api/admin/departments/{department['id']}",
        json={"description": "Updated cache test"},
        headers=_auth(admin_token),
    )
    assert upd_dept.status_code == 200
    assert await redis_client.exists(departments_all_key()) == 0

    # Prime user cache via /auth/me, then deactivate -> invalidates user key
    me_res = await client.get("/api/auth/me", headers=_auth(student["token"]))
    assert me_res.status_code == 200
    assert await redis_client.exists(user_key(student["id"])) == 1

    deact = await client.delete(
        f"/api/admin/users/{student['id']}/deactivate",
        headers=_auth(admin_token),
    )
    assert deact.status_code == 204
    assert await redis_client.exists(user_key(student["id"])) == 0