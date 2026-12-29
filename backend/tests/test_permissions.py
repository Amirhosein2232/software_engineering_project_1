"""Authorization matrix: each role blocked from the others' areas."""

import pytest
from tests.conftest import _auth


# ===========================================================================
# STUDENT blocked from operator + admin areas
# ===========================================================================


@pytest.mark.asyncio
async def test_student_cannot_use_operator_endpoints(client, student):
    assert (
        await client.get("/api/operator/tickets", headers=_auth(student["token"]))
    ).status_code == 403
    assert (
        await client.get(
            "/api/operator/departments", headers=_auth(student["token"])
        )
    ).status_code == 403


@pytest.mark.asyncio
async def test_student_cannot_use_admin_endpoints(client, student):
    assert (
        await client.get("/api/admin/users", headers=_auth(student["token"]))
    ).status_code == 403
    assert (
        await client.get("/api/admin/tickets", headers=_auth(student["token"]))
    ).status_code == 403


# ===========================================================================
# OPERATOR blocked from admin + student-only areas
# ===========================================================================


@pytest.mark.asyncio
async def test_operator_cannot_use_admin_reads(client, operator):
    assert (
        await client.get("/api/admin/users", headers=_auth(operator["token"]))
    ).status_code == 403
    assert (
        await client.get("/api/admin/departments", headers=_auth(operator["token"]))
    ).status_code == 403


@pytest.mark.asyncio
async def test_operator_cannot_use_admin_writes(client, operator, student):
    # Create department
    assert (
        await client.post(
            "/api/admin/departments",
            json={"name": "Hacked Dept"},
            headers=_auth(operator["token"]),
        )
    ).status_code == 403
    # Change a user's role
    assert (
        await client.patch(
            f"/api/admin/users/{student['id']}",
            json={"role_id": 3},
            headers=_auth(operator["token"]),
        )
    ).status_code == 403
    # Route a ticket (admin-only lifecycle op)
    assert (
        await client.patch(
            "/api/admin/tickets/1/department",
            json={"department_id": 1},
            headers=_auth(operator["token"]),
        )
    ).status_code == 403


@pytest.mark.asyncio
async def test_operator_cannot_use_student_endpoints(client, operator):
    # Students create tickets; operators don't.
    assert (
        await client.post(
            "/api/student/tickets",
            json={
                "title": "Should Fail",
                "description": "Operators cannot create tickets.",
                "category_id": 1,
            },
            headers=_auth(operator["token"]),
        )
    ).status_code == 403
    assert (
        await client.get("/api/student/tickets", headers=_auth(operator["token"]))
    ).status_code == 403


# ===========================================================================
# ADMIN can access admin area (positive guard)
# ===========================================================================


@pytest.mark.asyncio
async def test_admin_can_use_admin_endpoints(client, admin):
    assert (
        await client.get("/api/admin/users", headers=_auth(admin["token"]))
    ).status_code == 200
    assert (
        await client.get("/api/admin/tickets", headers=_auth(admin["token"]))
    ).status_code == 200


# ===========================================================================
# Cross-role ticket isolation (already covered functionally in
# test_student.py / test_operator.py, but the RBAC boundary is worth
# one explicit check: a student never sees operator-only endpoints even
# on their own ticket, and vice versa.)
# ===========================================================================


@pytest.mark.asyncio
async def test_student_cannot_resolve_via_operator_route(client, student):
    # `resolved` is a state only operators can set.
    assert (
        await client.post(
            "/api/operator/tickets/1/resolve",
            json={},
            headers=_auth(student["token"]),
        )
    ).status_code == 403


@pytest.mark.asyncio
async def test_operator_cannot_deactivate_admin(client, operator, admin):
    # Deactivation is admin-only; even targeting another admin is 403 for an
    # operator (they're not in the admin role at all).
    assert (
        await client.delete(
            f"/api/admin/users/{admin['id']}/deactivate",
            headers=_auth(operator["token"]),
        )
    ).status_code == 403