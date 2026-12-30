"""Admin module: RBAC guards, users, departments, categories, tickets & history."""

import pytest
from sqlalchemy import select, text
from tests.conftest import _auth


async def _get_role_id(db_session, role_name: str) -> int:
    res = await db_session.execute(
        text("SELECT id FROM roles WHERE name = :name"),
        {"name": role_name},
    )
    return res.scalar_one()


async def _create_admin_user(client, db_session) -> dict:
    from src.modules.auth.models import User
    from src.shared.security import hash_password

    admin_role_id = await _get_role_id(db_session, "admin")
    admin_user = User(
        username="admin_test",
        email="admin_test@example.com",
        password_hash=hash_password("AdminPass1234"),
        full_name="Admin Test",
        role_id=admin_role_id,
        is_active=True,
    )
    db_session.add(admin_user)
    await db_session.flush()

    login = await client.post(
        "/api/auth/login",
        json={"username": "admin_test", "password": "AdminPass1234"},
    )
    assert login.status_code == 200, login.text
    return {
        "id": admin_user.id,
        "username": admin_user.username,
        "token": login.json()["access_token"],
    }


# ===========================================================================
# RBAC GUARDS
# ===========================================================================


@pytest.mark.asyncio
async def test_admin_endpoints_reject_non_admin_roles(client, student, operator):
    for token in (student["token"], operator["token"]):
        assert (
            await client.get("/api/admin/users", headers=_auth(token))
        ).status_code == 403
        assert (
            await client.get("/api/admin/departments", headers=_auth(token))
        ).status_code == 403
        assert (
            await client.get("/api/admin/categories", headers=_auth(token))
        ).status_code == 403
        assert (
            await client.get("/api/admin/tickets", headers=_auth(token))
        ).status_code == 403


# ===========================================================================
# USERS CRUD & LIFECYCLE
# ===========================================================================


@pytest.mark.asyncio
async def test_admin_users_crud_search_and_activation(
    client, db_session, student
):
    admin = await _create_admin_user(client, db_session)
    student_role_id = await _get_role_id(db_session, "student")
    operator_role_id = await _get_role_id(db_session, "operator")

    # List & search
    listed = await client.get(
        "/api/admin/users",
        params={"page": 1, "size": 20, "role": "student", "search": "student_one"},
        headers=_auth(admin["token"]),
    )
    assert listed.status_code == 200, listed.text
    assert listed.json()["total"] >= 1

    # Detail & 404
    detail = await client.get(
        f"/api/admin/users/{student['id']}", headers=_auth(admin["token"])
    )
    assert detail.status_code == 200
    assert detail.json()["id"] == student["id"]
    assert (
        await client.get("/api/admin/users/999999", headers=_auth(admin["token"]))
    ).status_code == 404

    # Create operator user
    created = await client.post(
        "/api/admin/users",
        json={
            "username": "created_op",
            "email": "created_op@example.com",
            "password": "StrongPass1234",
            "full_name": "Created Operator",
            "role_id": operator_role_id,
        },
        headers=_auth(admin["token"]),
    )
    assert created.status_code == 201, created.text
    created_id = created.json()["id"]

    # Duplicate username/email -> 409
    dup = await client.post(
        "/api/admin/users",
        json={
            "username": "created_op",
            "email": "created_op@example.com",
            "password": "StrongPass1234",
            "role_id": operator_role_id,
        },
        headers=_auth(admin["token"]),
    )
    assert dup.status_code == 409

    # Update user
    updated = await client.patch(
        f"/api/admin/users/{created_id}",
        json={"full_name": "Renamed Operator", "role_id": student_role_id},
        headers=_auth(admin["token"]),
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["full_name"] == "Renamed Operator"

    # Deactivate -> 204, second deactivate -> 409
    deact = await client.delete(
        f"/api/admin/users/{created_id}/deactivate",
        headers=_auth(admin["token"]),
    )
    assert deact.status_code == 204
    assert (
        await client.delete(
            f"/api/admin/users/{created_id}/deactivate",
            headers=_auth(admin["token"]),
        )
    ).status_code == 409

    # Activate -> 200, second activate -> 409
    act = await client.patch(
        f"/api/admin/users/{created_id}/activate",
        headers=_auth(admin["token"]),
    )
    assert act.status_code == 200
    assert act.json()["is_active"] is True
    assert (
        await client.patch(
            f"/api/admin/users/{created_id}/activate",
            headers=_auth(admin["token"]),
        )
    ).status_code == 409


# ===========================================================================
# DEPARTMENTS & MEMBERS
# ===========================================================================


@pytest.mark.asyncio
async def test_admin_departments_members_and_delete_guards(
    client, db_session, student, operator, category, routed_ticket
):
    admin = await _create_admin_user(client, db_session)

    # Create department
    created = await client.post(
        "/api/admin/departments",
        json={"name": "Helpdesk", "description": "General helpdesk"},
        headers=_auth(admin["token"]),
    )
    assert created.status_code == 201, created.text
    dept_id = created.json()["id"]

    # Duplicate name -> 409
    assert (
        await client.post(
            "/api/admin/departments",
            json={"name": "Helpdesk", "description": "Dup"},
            headers=_auth(admin["token"]),
        )
    ).status_code == 409

    # Update department
    patched = await client.patch(
        f"/api/admin/departments/{dept_id}",
        json={"description": "Updated helpdesk"},
        headers=_auth(admin["token"]),
    )
    assert patched.status_code == 200
    assert patched.json()["description"] == "Updated helpdesk"

    # Add member -> 201, duplicate -> 409
    add_mem = await client.post(
        f"/api/admin/departments/{dept_id}/members",
        json={"user_id": operator["id"]},
        headers=_auth(admin["token"]),
    )
    assert add_mem.status_code == 201, add_mem.text
    assert (
        await client.post(
            f"/api/admin/departments/{dept_id}/members",
            json={"user_id": operator["id"]},
            headers=_auth(admin["token"]),
        )
    ).status_code == 409

    # Detail includes member
    detail = await client.get(
        f"/api/admin/departments/{dept_id}", headers=_auth(admin["token"])
    )
    assert detail.status_code == 200

    # Remove member -> 204, missing -> 404
    assert (
        await client.delete(
            f"/api/admin/departments/{dept_id}/members/{operator['id']}",
            headers=_auth(admin["token"]),
        )
    ).status_code == 204
    assert (
        await client.delete(
            f"/api/admin/departments/{dept_id}/members/{operator['id']}",
            headers=_auth(admin["token"]),
        )
    ).status_code == 404

    # Delete empty department -> 204
    assert (
        await client.delete(
            f"/api/admin/departments/{dept_id}", headers=_auth(admin["token"])
        )
    ).status_code == 204
    assert (
        await client.delete(
            f"/api/admin/departments/{dept_id}", headers=_auth(admin["token"])
        )
    ).status_code == 404

    # Department with routed ticket cannot be deleted -> 409
    routed_dept_id = (
        await db_session.execute(
            text(
                "SELECT department_id FROM ticket_assignments WHERE ticket_id = :tid"
            ),
            {"tid": routed_ticket["id"]},
        )
    ).scalar_one()
    assert (
        await client.delete(
            f"/api/admin/departments/{routed_dept_id}",
            headers=_auth(admin["token"]),
        )
    ).status_code == 409


# ===========================================================================
# CATEGORIES CRUD & DELETE GUARD
# ===========================================================================


@pytest.mark.asyncio
async def test_admin_categories_crud_and_delete_guard(
    client, db_session, category, routed_ticket
):
    admin = await _create_admin_user(client, db_session)

    created = await client.post(
        "/api/admin/categories",
        json={"name": "Scholarships", "description": "Grants & aid"},
        headers=_auth(admin["token"]),
    )
    assert created.status_code == 201, created.text
    cat_id = created.json()["id"]

    # Duplicate -> 409
    assert (
        await client.post(
            "/api/admin/categories",
            json={"name": "Scholarships", "description": "Dup"},
            headers=_auth(admin["token"]),
        )
    ).status_code == 409

    # Update
    updated = await client.patch(
        f"/api/admin/categories/{cat_id}",
        json={"description": "Updated grants"},
        headers=_auth(admin["token"]),
    )
    assert updated.status_code == 200

    # Delete unused -> 204
    assert (
        await client.delete(
            f"/api/admin/categories/{cat_id}", headers=_auth(admin["token"])
        )
    ).status_code == 204

    # Category referenced by routed_ticket -> 409
    assert (
        await client.delete(
            f"/api/admin/categories/{category['id']}",
            headers=_auth(admin["token"]),
        )
    ).status_code == 409


# ===========================================================================
# TICKETS ROUTING, ASSIGNMENT, FORCE-RELEASE, REOPEN & HISTORY
# ===========================================================================


@pytest.mark.asyncio
async def test_admin_ticket_routing_assignment_lifecycle_and_history(
    client, db_session, student, operator, category, department, routed_ticket
):
    from src.modules.catalog.models import Department, DepartmentMember

    admin = await _create_admin_user(client, db_session)
    ticket_id = routed_ticket["id"]

    # The `routed_ticket` fixture may already have added `operator` as a member
    # of `department` — guard against inserting the same (department_id, user_id)
    # pair twice, which would violate the composite PK.
    existing_member = (
        await db_session.execute(
            select(DepartmentMember).where(
                DepartmentMember.department_id == department["id"],
                DepartmentMember.user_id == operator["id"],
            )
        )
    ).scalar_one_or_none()
    if existing_member is None:
        db_session.add(
            DepartmentMember(
                department_id=department["id"], user_id=operator["id"]
            )
        )
        await db_session.flush()

    # List tickets with filters
    listed = await client.get(
        "/api/admin/tickets",
        params={"assigned": "none", "tracking_number": routed_ticket["tracking_number"]},
        headers=_auth(admin["token"]),
    )
    assert listed.status_code == 200, listed.text
    assert [t["id"] for t in listed.json()["items"]] == [ticket_id]

    # Detail & 404
    detail = await client.get(
        f"/api/admin/tickets/{ticket_id}", headers=_auth(admin["token"])
    )
    assert detail.status_code == 200
    assert (
        await client.get("/api/admin/tickets/999999", headers=_auth(admin["token"]))
    ).status_code == 404

    # Re-route to another department
    other_dept = Department(name="Escalations", description="Escalations")
    db_session.add(other_dept)
    await db_session.flush()

    rerouted = await client.patch(
        f"/api/admin/tickets/{ticket_id}/department",
        json={"department_id": other_dept.id},
        headers=_auth(admin["token"]),
    )
    assert rerouted.status_code == 200, rerouted.text
    assert rerouted.json()["department_id"] == other_dept.id

    # Operator not in other_dept -> 400
    bad_assign = await client.patch(
        f"/api/admin/tickets/{ticket_id}/assignee",
        json={"operator_id": operator["id"], "note": "Direct assign"},
        headers=_auth(admin["token"]),
    )
    assert bad_assign.status_code == 400

    # Route back to operator's department and assign operator
    await client.patch(
        f"/api/admin/tickets/{ticket_id}/department",
        json={"department_id": department["id"]},
        headers=_auth(admin["token"]),
    )
    assigned = await client.patch(
        f"/api/admin/tickets/{ticket_id}/assignee",
        json={"operator_id": operator["id"], "note": "Assigned by admin"},
        headers=_auth(admin["token"]),
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["status"] == "in_progress"

    # Already assigned -> 409 on department change & 409 on duplicate assignee
    assert (
        await client.patch(
            f"/api/admin/tickets/{ticket_id}/department",
            json={"department_id": other_dept.id},
            headers=_auth(admin["token"]),
        )
    ).status_code == 409
    assert (
        await client.patch(
            f"/api/admin/tickets/{ticket_id}/assignee",
            json={"operator_id": operator["id"]},
            headers=_auth(admin["token"]),
        )
    ).status_code == 409

    # Force release -> 200, back to registered
    released = await client.delete(
        f"/api/admin/tickets/{ticket_id}/assignment",
        headers=_auth(admin["token"]),
    )
    assert released.status_code == 200, released.text
    assert released.json()["status"] == "registered"

    # Reopen non-resolved ticket -> 400
    assert (
        await client.post(
            f"/api/admin/tickets/{ticket_id}/reopen",
            json={"note": "Too early"},
            headers=_auth(admin["token"]),
        )
    ).status_code == 400

    # Assign operator again, then have the operator resolve the ticket
    assigned2 = await client.patch(
        f"/api/admin/tickets/{ticket_id}/assignee",
        json={"operator_id": operator["id"]},
        headers=_auth(admin["token"]),
    )
    assert assigned2.status_code == 200, assigned2.text
    resolved = await client.post(
        f"/api/operator/tickets/{ticket_id}/resolve",
        json={"note": "Done"},
        headers=_auth(operator["token"]),
    )
    assert resolved.status_code == 200

    reopened = await client.post(
        f"/api/admin/tickets/{ticket_id}/reopen",
        json={"note": "Student reopened"},
        headers=_auth(admin["token"]),
    )
    assert reopened.status_code == 200, reopened.text
    assert reopened.json()["status"] == "registered"
    assert reopened.json()["closed_at"] is None

    # History endpoint
    history = await client.get(
        f"/api/admin/tickets/{ticket_id}/history", headers=_auth(admin["token"])
    )
    assert history.status_code == 200
    assert len(history.json()) >= 1