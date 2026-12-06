"""Authorization matrix: each role blocked from the others' areas."""

import pytest
from tests.conftest import _auth


@pytest.mark.asyncio
async def test_student_cannot_use_operator_endpoints(client, student):
    r = await client.get("/api/operator/tickets", headers=_auth(student["token"]))
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_student_cannot_use_admin_endpoints(client, student):
    r = await client.get("/api/admin/users", headers=_auth(student["token"]))
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_operator_cannot_manage_users(client, operator):
    r = await client.get("/api/admin/users", headers=_auth(operator["token"]))
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_operator_cannot_create_department(client, operator):
    r = await client.post(
        "/api/admin/departments",
        json={"name": "Hacked Dept"},
        headers=_auth(operator["token"]),
    )
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_operator_cannot_change_user_roles(client, operator, student):
    r = await client.patch(
        f"/api/admin/users/{student['id']}",
        json={"role_id": 3},
        headers=_auth(operator["token"]),
    )
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_admin_can_list_users(client, admin):
    r = await client.get("/api/admin/users", headers=_auth(admin["token"]))
    assert r.status_code == 200