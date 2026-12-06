"""Authorization matrix: each role must be blocked from the others' areas."""

import pytest
from tests.conftest import _auth


@pytest.mark.asyncio
async def test_student_cannot_use_operator_endpoints(client, student):
    r = await client.get("/operator/tickets", headers=_auth(student["token"]))
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_student_cannot_use_admin_endpoints(client, student):
    r = await client.get("/admin/users", headers=_auth(student["token"]))
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_operator_cannot_manage_users(client, operator):
    r = await client.get("/admin/users", headers=_auth(operator["token"]))
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_operator_cannot_create_department(client, operator):
    r = await client.post(
        "/admin/departments",
        json={"name": "Hacked Dept", "description": "nope"},
        headers=_auth(operator["token"]),
    )
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_operator_cannot_change_roles(client, operator, student):
    r = await client.patch(
        f"/admin/users/{student['id']}",
        json={"role": "admin"},
        headers=_auth(operator["token"]),
    )
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_admin_can_list_users(client, admin):
    r = await client.get("/admin/users", headers=_auth(admin["token"]))
    assert r.status_code == 200
