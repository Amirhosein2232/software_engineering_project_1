"""Admin module: users, departments & members, categories, tickets & history."""

import uuid
import pytest
from sqlalchemy import text
from src.modules.student.models import Ticket
from tests.conftest import _auth


async def _role_id(db_session, role_name: str) -> int:
    res = await db_session.execute(
        text("SELECT id FROM roles WHERE name = :name"),
        {"name": role_name},
    )
    return res.scalar_one()


# ===========================================================================
# USERS
# ===========================================================================


@pytest.mark.asyncio
async def test_admin_list_and_filter_users(client, admin, student, operator):
    r = await client.get("/api/admin/users", headers=_auth(admin["token"]))
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["total"] >= 3
    usernames = [u["username"] for u in data["items"]]
    assert student["username"] in usernames
    assert operator["username"] in usernames

    r_role = await client.get(
        "/api/admin/users",
        params={"role": "operator"},
        headers=_auth(admin["token"]),
    )
    assert r_role.status_code == 200, r_role.text
    assert all(u["role_name"] == "operator" for u in r_role.json()["items"])

    r_search = await client.get(
        "/api/admin/users",
        params={"search": "student_one"},
        headers=_auth(admin["token"]),
    )
    assert r_search.status_code == 200, r_search.text
    assert any(u["id"] == student["id"] for u in r_search.json()["items"])


@pytest.mark.asyncio
async def test_admin_create_get_and_update_user(client, admin, db_session):
    op_role_id = await _role_id(db_session, "operator")

    # Missing both email and phone -> 422
    bad = await client.post(
        "/api/admin/users",
        json={
            "username": "no_contact_user",
            "password": "StrongPass1234",
            "role_id": op_role_id,
        },
        headers=_auth(admin["token"]),
    )
    assert bad.status_code == 422

    # Valid create with Iranian mobile normalization
    created_resp = await client.post(
        "/api/admin/users",
        json={
            "username": "admin_created_op",
            "password": "StrongPass1234",
            "role_id": op_role_id,
            "phone_number": "09123456789",
            "full_name": "Created Operator",
        },
        headers=_auth(admin["token"]),
    )
    assert created_resp.status_code == 201, created_resp.text
    created = created_resp.json()
    assert created["phone_number"] == "+989123456789"
    assert created["role_name"] == "operator"

    # Get single user
    got = await client.get(
        f"/api/admin/users/{created['id']}", headers=_auth(admin["token"])
    )
    assert got.status_code == 200
    assert got.json()["username"] == "admin_created_op"

    # Setting required email to null -> 422
    null_email = await client.patch(
        f"/api/admin/users/{created['id']}",
        json={"email": None},
        headers=_auth(admin["token"]),
    )
    assert null_email.status_code == 422

    # Update full_name
    updated = await client.patch(
        f"/api/admin/users/{created['id']}",
        json={"full_name": "Renamed Operator"},
        headers=_auth(admin["token"]),
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["full_name"] == "Renamed Operator"


@pytest.mark.asyncio
async def test_admin_role_change_blocked_when_operator_has_membership_or_ticket(
    client, admin, operator, department, routed_ticket, db_session
):
    student_role_id = await _role_id(db_session, "student")

    # Operator has department membership (from routed_ticket fixture) -> 409
    r_dept = await client.patch(
        f"/api/admin/users/{operator['id']}",
        json={"role_id": student_role_id},
        headers=_auth(admin["token"]),
    )
    assert r_dept.status_code == 409

    # Assign ticket to operator, then insert an active assignment row tied to
    # operator outside the department so active ticket check triggers even with 0 memberships
    await client.patch(
        f"/api/admin/tickets/{routed_ticket['id']}/assignee",
        json={"operator_id": operator["id"]},
        headers=_auth(admin["token"]),
    )
    await client.delete(
        f"/api/admin/departments/{department['id']}/members/{operator['id']}",
        headers=_auth(admin["token"]),
    )

    extra_dept_res = await client.post(
        "/api/admin/departments",
        json={"name": "Overflow Dept", "description": "Temp"},
        headers=_auth(admin["token"]),
    )
    assert extra_dept_res.status_code == 201
    extra_dept_id = extra_dept_res.json()["id"]

    other_ticket_res = await client.post(
        "/api/student/tickets",
        json={
            "title": "Active Assigned Ticket",
            "description": "Ticket actively assigned to operator.",
            "category_id": routed_ticket["category_id"],
        },
        headers=_auth(admin["token"]),
    )
    # Create via student endpoint using student token or insert directly via session
    res_row = await db_session.execute(
        text("SELECT id FROM users WHERE username = 'student_one'")
    )
    student_id = res_row.scalar_one()

    ticket = Ticket(
        tracking_number=f"T-{uuid.uuid4().hex[:10].upper()}",
        title="Assigned Ticket",
        description="Assigned to operator while not a member.",
        status="in_progress",
        category_id=routed_ticket["category_id"],
        creator_id=student_id,
    )
    db_session.add(ticket)
    await db_session.flush()

    await db_session.execute(
        text("""
            INSERT INTO ticket_assignments (ticket_id, department_id, assigned_to, assigned_by)
            VALUES (:tid, :did, :oid, :aid)
        """),
        {
            "tid": ticket.id,
            "did": extra_dept_id,
            "oid": operator["id"],
            "aid": admin["id"],
        },
    )
    await db_session.flush()

    r_ticket = await client.patch(
        f"/api/admin/users/{operator['id']}",
        json={"role_id": student_role_id},
        headers=_auth(admin["token"]),
    )
    assert r_ticket.status_code == 409


@pytest.mark.asyncio
async def test_admin_deactivate_self_blocked_and_reactivate_flow(
    client, admin, student
):
    self_resp = await client.delete(
        f"/api/admin/users/{admin['id']}/deactivate",
        headers=_auth(admin["token"]),
    )
    assert self_resp.status_code == 400

    deact = await client.delete(
        f"/api/admin/users/{student['id']}/deactivate",
        headers=_auth(admin["token"]),
    )
    assert deact.status_code == 204

    got_inactive = await client.get(
        f"/api/admin/users/{student['id']}",
        headers=_auth(admin["token"]),
    )
    assert got_inactive.status_code == 200
    assert got_inactive.json()["is_active"] is False

    # Reactivate -> 200
    act = await client.patch(
        f"/api/admin/users/{student['id']}/activate",
        headers=_auth(admin["token"]),
    )
    assert act.status_code == 200, act.text
    assert act.json()["is_active"] is True

    # Activating already-active user -> 409
    act_again = await client.patch(
        f"/api/admin/users/{student['id']}/activate",
        headers=_auth(admin["token"]),
    )
    assert act_again.status_code == 409


# ===========================================================================
# DEPARTMENTS & MEMBERS
# ===========================================================================


@pytest.mark.asyncio
async def test_admin_department_crud_and_delete_guard(
    client, admin, department, routed_ticket
):
    # Blank name -> 422
    blank = await client.post(
        "/api/admin/departments",
        json={"name": "   ", "description": "Blank"},
        headers=_auth(admin["token"]),
    )
    assert blank.status_code == 422

    # Create + list + detail
    created_resp = await client.post(
        "/api/admin/departments",
        json={"name": "Facilities", "description": "Campus maintenance"},
        headers=_auth(admin["token"]),
    )
    assert created_resp.status_code == 201, created_resp.text
    dept_id = created_resp.json()["id"]

    listed = await client.get("/api/admin/departments", headers=_auth(admin["token"]))
    assert listed.status_code == 200
    assert any(d["id"] == dept_id for d in listed.json())

    detail = await client.get(
        f"/api/admin/departments/{dept_id}", headers=_auth(admin["token"])
    )
    assert detail.status_code == 200
    assert detail.json()["members"] == []

    # Update with name=None -> 422
    null_name = await client.patch(
        f"/api/admin/departments/{dept_id}",
        json={"name": None},
        headers=_auth(admin["token"]),
    )
    assert null_name.status_code == 422

    # Update description
    patched = await client.patch(
        f"/api/admin/departments/{dept_id}",
        json={"description": "Updated maintenance"},
        headers=_auth(admin["token"]),
    )
    assert patched.status_code == 200
    assert patched.json()["description"] == "Updated maintenance"

    # Department with ticket assignment (routed_ticket fixture) cannot be deleted -> 409
    blocked_delete = await client.delete(
        f"/api/admin/departments/{department['id']}",
        headers=_auth(admin["token"]),
    )
    assert blocked_delete.status_code == 409

    # Unused department can be deleted -> 204
    deleted = await client.delete(
        f"/api/admin/departments/{dept_id}",
        headers=_auth(admin["token"]),
    )
    assert deleted.status_code == 204


@pytest.mark.asyncio
async def test_admin_department_members_and_removal_releases_ticket(
    client, admin, student, operator, department, routed_ticket
):
    # Non-operator cannot be added as member -> 400
    non_op = await client.post(
        f"/api/admin/departments/{department['id']}/members",
        json={"user_id": student["id"]},
        headers=_auth(admin["token"]),
    )
    assert non_op.status_code == 400

    # Duplicate member (operator already added in routed_ticket fixture) -> 409
    dup = await client.post(
        f"/api/admin/departments/{department['id']}/members",
        json={"user_id": operator["id"]},
        headers=_auth(admin["token"]),
    )
    assert dup.status_code == 409

    # Assign ticket to operator, then remove operator from department
    assigned = await client.patch(
        f"/api/admin/tickets/{routed_ticket['id']}/assignee",
        json={"operator_id": operator["id"]},
        headers=_auth(admin["token"]),
    )
    assert assigned.status_code == 200
    assert assigned.json()["status"] == "in_progress"

    removed = await client.delete(
        f"/api/admin/departments/{department['id']}/members/{operator['id']}",
        headers=_auth(admin["token"]),
    )
    assert removed.status_code == 204

    # Ticket should be unassigned and back in registered status
    ticket_after = await client.get(
        f"/api/admin/tickets/{routed_ticket['id']}",
        headers=_auth(admin["token"]),
    )
    assert ticket_after.status_code == 200
    assert ticket_after.json()["status"] == "registered"
    assert ticket_after.json()["assigned_to"] is None


# ===========================================================================
# CATEGORIES
# ===========================================================================


@pytest.mark.asyncio
async def test_admin_category_crud_and_delete_guard(
    client, admin, category, routed_ticket
):
    # Cannot delete category referenced by routed_ticket -> 409
    blocked = await client.delete(
        f"/api/admin/categories/{category['id']}",
        headers=_auth(admin["token"]),
    )
    assert blocked.status_code == 409

    # List categories
    listed = await client.get("/api/admin/categories", headers=_auth(admin["token"]))
    assert listed.status_code == 200
    assert any(c["id"] == category["id"] for c in listed.json())

    # Create, update (including name=None -> 422), and delete unused category
    created_resp = await client.post(
        "/api/admin/categories",
        json={"name": "Dormitory", "description": "Housing requests"},
        headers=_auth(admin["token"]),
    )
    assert created_resp.status_code == 201, created_resp.text
    cat_id = created_resp.json()["id"]

    null_name = await client.patch(
        f"/api/admin/categories/{cat_id}",
        json={"name": None},
        headers=_auth(admin["token"]),
    )
    assert null_name.status_code == 422

    patched = await client.patch(
        f"/api/admin/categories/{cat_id}",
        json={"name": "Dormitory & Housing"},
        headers=_auth(admin["token"]),
    )
    assert patched.status_code == 200
    assert patched.json()["name"] == "Dormitory & Housing"

    deleted = await client.delete(
        f"/api/admin/categories/{cat_id}",
        headers=_auth(admin["token"]),
    )
    assert deleted.status_code == 204


# ===========================================================================
# TICKETS, ASSIGNMENT, REOPEN & HISTORY
# ===========================================================================


@pytest.mark.asyncio
async def test_admin_ticket_list_filters_and_unknown_creator_fallback(
    client, admin, student, routed_ticket, db_session
):
    r = await client.get(
        "/api/admin/tickets",
        params={
            "tracking_number": routed_ticket["tracking_number"],
            "assigned": "none",
        },
        headers=_auth(admin["token"]),
    )
    assert r.status_code == 200, r.text
    items = r.json()["items"]
    assert len(items) == 1
    assert items[0]["id"] == routed_ticket["id"]
    assert items[0]["creator"]["id"] == student["id"]

    # Missing/deleted creator -> returns id=0, username="unknown"
    await db_session.execute(
        text("UPDATE tickets SET creator_id = NULL WHERE id = :tid"),
        {"tid": routed_ticket["id"]},
    )
    await db_session.flush()

    detail = await client.get(
        f"/api/admin/tickets/{routed_ticket['id']}",
        headers=_auth(admin["token"]),
    )
    assert detail.status_code == 200, detail.text
    assert detail.json()["creator"] == {
        "id": 0,
        "username": "unknown",
        "full_name": None,
        "student_number": None,
    }


@pytest.mark.asyncio
async def test_admin_assign_force_release_reopen_and_history(
    client, admin, operator, department, routed_ticket
):
    ticket_id = routed_ticket["id"]

    # Assign operator -> status becomes in_progress
    assign_resp = await client.patch(
        f"/api/admin/tickets/{ticket_id}/assignee",
        json={"operator_id": operator["id"], "note": "Assigned by admin"},
        headers=_auth(admin["token"]),
    )
    assert assign_resp.status_code == 200, assign_resp.text
    assert assign_resp.json()["status"] == "in_progress"
    assert assign_resp.json()["assigned_to"]["id"] == operator["id"]

    # Routing while assigned -> 409
    route_conflict = await client.patch(
        f"/api/admin/tickets/{ticket_id}/department",
        json={"department_id": department["id"]},
        headers=_auth(admin["token"]),
    )
    assert route_conflict.status_code == 409

    # Force release -> assigned_to is null, status returns to registered
    release_resp = await client.delete(
        f"/api/admin/tickets/{ticket_id}/assignment",
        headers=_auth(admin["token"]),
    )
    assert release_resp.status_code == 200, release_resp.text
    assert release_resp.json()["assigned_to"] is None
    assert release_resp.json()["status"] == "registered"

    # Reopening a non-resolved ticket -> 400
    reopen_not_resolved = await client.post(
        f"/api/admin/tickets/{ticket_id}/reopen",
        headers=_auth(admin["token"]),
    )
    assert reopen_not_resolved.status_code == 400

    # Claim as operator and resolve, then reopen via admin
    await client.post(
        f"/api/operator/tickets/{ticket_id}/assign",
        json={},
        headers=_auth(operator["token"]),
    )
    resolved = await client.post(
        f"/api/operator/tickets/{ticket_id}/resolve",
        json={},
        headers=_auth(operator["token"]),
    )
    assert resolved.status_code == 200

    reopened = await client.post(
        f"/api/admin/tickets/{ticket_id}/reopen",
        json={"note": "Issue recurred"},
        headers=_auth(admin["token"]),
    )
    assert reopened.status_code == 200, reopened.text
    assert reopened.json()["status"] == "registered"
    assert reopened.json()["assigned_to"] is None

    # Check status history
    history = await client.get(
        f"/api/admin/tickets/{ticket_id}/history",
        headers=_auth(admin["token"]),
    )
    assert history.status_code == 200, history.text
    statuses = [h["new_status"] for h in history.json()]
    assert "in_progress" in statuses
    assert "resolved" in statuses
    assert statuses[-1] == "registered"