"""Operator module: departments, queue filters, assignments, locking, history & messaging."""

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from tests.conftest import _auth, _register_and_login


async def _create_ticket_in_department(
    client: AsyncClient,
    db_session: AsyncSession,
    *,
    student: dict,
    category_id: int,
    department_id: int,
    title: str = "Queued Ticket",
    assigned_to: int | None = None,
    status: str = "registered",
    ended_at=None,
) -> dict:
    from src.modules.tickets.models import TicketAssignment

    res = await client.post(
        "/api/student/tickets",
        json={
            "title": title,
            "description": "Detailed description for operator queue testing.",
            "category_id": category_id,
        },
        headers=_auth(student["token"]),
    )
    assert res.status_code == 201, res.text
    ticket = res.json()

    assignment = TicketAssignment(
        ticket_id=ticket["id"],
        department_id=department_id,
        assigned_to=assigned_to,
        assigned_by=assigned_to,
        ended_at=ended_at,
    )
    db_session.add(assignment)
    await db_session.flush()

    if status != "registered":
        await db_session.execute(
            text("UPDATE tickets SET status = :st WHERE id = :tid"),
            {"st": status, "tid": ticket["id"]},
        )
        await db_session.flush()

    return ticket


# ===========================================================================
# DEPARTMENTS & QUEUE ISOLATION
# ===========================================================================


@pytest.mark.asyncio
async def test_operator_without_departments_gets_empty_lists(client, operator):
    depts = await client.get(
        "/api/operator/departments", headers=_auth(operator["token"])
    )
    assert depts.status_code == 200
    assert depts.json() == []

    tickets = await client.get(
        "/api/operator/tickets", headers=_auth(operator["token"])
    )
    assert tickets.status_code == 200
    assert tickets.json() == {
        "items": [],
        "total": 0,
        "page": 1,
        "size": 20,
        "pages": 0,
    }


@pytest.mark.asyncio
async def test_operator_departments_filters_pagination_and_isolation(
    client, db_session, student, operator, category, department
):
    from src.modules.catalog.models import Category, Department, DepartmentMember

    other_dept = Department(name="Admissions", description="Admissions office")
    other_cat = Category(name="Tuition", description="Payments")
    db_session.add_all([other_dept, other_cat])
    await db_session.flush()

    operator2 = await _register_and_login(
        client,
        db_session,
        "operator_two",
        "operator2@example.com",
        role_name="operator",
    )

    db_session.add_all(
        [
            DepartmentMember(
                department_id=department["id"], user_id=operator["id"]
            ),
            DepartmentMember(
                department_id=department["id"], user_id=operator2["id"]
            ),
        ]
    )
    await db_session.flush()

    # Check departments ordering
    depts = await client.get(
        "/api/operator/departments", headers=_auth(operator["token"])
    )
    assert depts.status_code == 200
    assert [d["id"] for d in depts.json()] == [department["id"]]

    # Ticket in another department (must be invisible)
    foreign_dept_ticket = await _create_ticket_in_department(
        client,
        db_session,
        student=student,
        category_id=category["id"],
        department_id=other_dept.id,
        title="Other Dept Ticket",
    )

    # Unassigned ticket in my department
    t_unassigned = await _create_ticket_in_department(
        client,
        db_session,
        student=student,
        category_id=category["id"],
        department_id=department["id"],
        title="Unassigned Ticket",
    )

    # Active ticket assigned to me
    t_mine = await _create_ticket_in_department(
        client,
        db_session,
        student=student,
        category_id=other_cat.id,
        department_id=department["id"],
        title="My Active Ticket",
        assigned_to=operator["id"],
        status="in_progress",
    )

    # Ticket assigned to operator2
    t_op2 = await _create_ticket_in_department(
        client,
        db_session,
        student=student,
        category_id=category["id"],
        department_id=department["id"],
        title="Operator2 Ticket",
        assigned_to=operator2["id"],
        status="in_progress",
    )

    # Foreign department_id -> 403
    forbidden_dept = await client.get(
        "/api/operator/tickets",
        params={"department_id": other_dept.id},
        headers=_auth(operator["token"]),
    )
    assert forbidden_dept.status_code == 403

    # assigned=unassigned
    unassigned_res = await client.get(
        "/api/operator/tickets",
        params={"assigned": "unassigned", "department_id": department["id"]},
        headers=_auth(operator["token"]),
    )
    assert unassigned_res.status_code == 200
    assert [t["id"] for t in unassigned_res.json()["items"]] == [
        t_unassigned["id"]
    ]

    # assigned=me
    me_res = await client.get(
        "/api/operator/tickets",
        params={"assigned": "me"},
        headers=_auth(operator["token"]),
    )
    assert me_res.status_code == 200
    assert [t["id"] for t in me_res.json()["items"]] == [t_mine["id"]]

    # assigned=all + pagination + tracking_number + category_id + status
    all_res = await client.get(
        "/api/operator/tickets",
        params={"assigned": "all", "page": 1, "size": 2},
        headers=_auth(operator["token"]),
    )
    assert all_res.status_code == 200
    all_data = all_res.json()
    assert all_data["total"] == 3
    assert all_data["pages"] == 2
    all_ids = [t["id"] for t in all_data["items"]]
    assert foreign_dept_ticket["id"] not in all_ids
    assert t_op2["id"] in all_ids

    by_tracking = await client.get(
        "/api/operator/tickets",
        params={"tracking_number": t_mine["tracking_number"]},
        headers=_auth(operator["token"]),
    )
    assert [t["id"] for t in by_tracking.json()["items"]] == [t_mine["id"]]

    by_cat_status = await client.get(
        "/api/operator/tickets",
        params={"category_id": other_cat.id, "status": "in_progress"},
        headers=_auth(operator["token"]),
    )
    assert [t["id"] for t in by_cat_status.json()["items"]] == [t_mine["id"]]


@pytest.mark.asyncio
async def test_operator_get_ticket_detail_and_404_guards(
    client, db_session, student, operator, category, department
):
    from src.modules.catalog.models import Department, DepartmentMember

    other_dept = Department(name="Billing", description="Billing")
    db_session.add(other_dept)
    await db_session.flush()

    db_session.add(
        DepartmentMember(department_id=department["id"], user_id=operator["id"])
    )
    await db_session.flush()

    own_ticket = await _create_ticket_in_department(
        client,
        db_session,
        student=student,
        category_id=category["id"],
        department_id=department["id"],
        title="Inspect Me",
    )
    foreign_ticket = await _create_ticket_in_department(
        client,
        db_session,
        student=student,
        category_id=category["id"],
        department_id=other_dept.id,
        title="Foreign Dept",
    )

    detail = await client.get(
        f"/api/operator/tickets/{own_ticket['id']}",
        headers=_auth(operator["token"]),
    )
    assert detail.status_code == 200
    body = detail.json()
    assert body["id"] == own_ticket["id"]
    assert body["department_id"] == department["id"]
    assert body["creator"]["username"] == student["username"]

    assert (
        await client.get(
            f"/api/operator/tickets/{foreign_ticket['id']}",
            headers=_auth(operator["token"]),
        )
    ).status_code == 404
    assert (
        await client.get(
            "/api/operator/tickets/999999",
            headers=_auth(operator["token"]),
        )
    ).status_code == 404


# ===========================================================================
# CLAIM & CONFLICT GUARDS
# ===========================================================================


@pytest.mark.asyncio
async def test_operator_assign_success_guards_and_conflict(
    client, db_session, student, operator, category, department, routed_ticket
):
    ticket_id = routed_ticket["id"]

    # Claim success -> 201
    claimed = await client.post(
        f"/api/operator/tickets/{ticket_id}/assign",
        json={"note": "Picking this up"},
        headers=_auth(operator["token"]),
    )
    assert claimed.status_code == 201, claimed.text
    assert claimed.json()["status"] == "in_progress"
    assert claimed.json()["assigned_to"]["id"] == operator["id"]

    hist = await db_session.execute(
        text(
            """
            SELECT old_status, new_status, changed_by
            FROM ticket_status_history
            WHERE ticket_id = :tid
            ORDER BY id DESC LIMIT 1
            """
        ),
        {"tid": ticket_id},
    )
    row = hist.one()
    assert row == ("registered", "in_progress", operator["id"])

    # Already assigned -> 409
    dup_claim = await client.post(
        f"/api/operator/tickets/{ticket_id}/assign",
        json={},
        headers=_auth(operator["token"]),
    )
    assert dup_claim.status_code == 409

    # Foreign department ticket -> 404
    from src.modules.catalog.models import Department

    other_dept = Department(name="Library", description="Library")
    db_session.add(other_dept)
    await db_session.flush()
    foreign_ticket = await _create_ticket_in_department(
        client,
        db_session,
        student=student,
        category_id=category["id"],
        department_id=other_dept.id,
    )
    foreign_claim = await client.post(
        f"/api/operator/tickets/{foreign_ticket['id']}/assign",
        json={},
        headers=_auth(operator["token"]),
    )
    assert foreign_claim.status_code == 404

    # ------------------------------------------------------------------
    # Guard: an already-claimed ticket cannot be claimed by another
    # operator. This exercises the same 409 path a concurrent race would
    # hit, without needing a second DB connection (which the transaction-
    # per-test fixture cannot provide — uncommitted test data is not
    # visible to new connections).
    # ------------------------------------------------------------------
    race_ticket = await _create_ticket_in_department(
        client,
        db_session,
        student=student,
        category_id=category["id"],
        department_id=department["id"],
        title="Race Ticket",
    )
    operator2 = await _register_and_login(
        client,
        db_session,
        "operator_race",
        "operator_race@example.com",
        role_name="operator",
    )
    from src.modules.catalog.models import DepartmentMember

    db_session.add(
        DepartmentMember(department_id=department["id"], user_id=operator2["id"])
    )
    await db_session.commit()

    r1 = await client.post(
        f"/api/operator/tickets/{race_ticket['id']}/assign",
        json={},
        headers=_auth(operator["token"]),
    )
    assert r1.status_code == 201, r1.text

    r2 = await client.post(
        f"/api/operator/tickets/{race_ticket['id']}/assign",
        json={},
        headers=_auth(operator2["token"]),
    )
    assert r2.status_code == 409


# ===========================================================================
# STATUS TRANSITIONS, RELEASE & RESOLVE
# ===========================================================================


@pytest.mark.asyncio
async def test_operator_status_transitions_release_and_resolve(
    client, db_session, operator, routed_ticket
):
    ticket_id = routed_ticket["id"]

    operator2 = await _register_and_login(
        client,
        db_session,
        "operator_other",
        "operator_other@example.com",
        role_name="operator",
    )
    from src.modules.catalog.models import DepartmentMember

    dept_row = await db_session.execute(
        text(
            "SELECT department_id FROM ticket_assignments WHERE ticket_id = :tid"
        ),
        {"tid": ticket_id},
    )
    dept_id = dept_row.scalar_one()
    db_session.add(
        DepartmentMember(department_id=dept_id, user_id=operator2["id"])
    )
    await db_session.flush()

    # Claim
    claim = await client.post(
        f"/api/operator/tickets/{ticket_id}/assign",
        json={},
        headers=_auth(operator["token"]),
    )
    assert claim.status_code == 201

    # Invalid literal -> 422
    bad_literal = await client.patch(
        f"/api/operator/tickets/{ticket_id}/status",
        json={"new_status": "resolved"},
        headers=_auth(operator["token"]),
    )
    assert bad_literal.status_code == 422

    # Non-assigned operator -> 403
    forbidden_status = await client.patch(
        f"/api/operator/tickets/{ticket_id}/status",
        json={"new_status": "waiting_for_student"},
        headers=_auth(operator2["token"]),
    )
    assert forbidden_status.status_code == 403

    # Valid transitions: in_progress -> waiting_for_student -> in_progress
    to_waiting = await client.patch(
        f"/api/operator/tickets/{ticket_id}/status",
        json={"new_status": "waiting_for_student"},
        headers=_auth(operator["token"]),
    )
    assert to_waiting.status_code == 200
    assert to_waiting.json()["status"] == "waiting_for_student"

    back_to_progress = await client.patch(
        f"/api/operator/tickets/{ticket_id}/status",
        json={"new_status": "in_progress"},
        headers=_auth(operator["token"]),
    )
    assert back_to_progress.status_code == 200
    assert back_to_progress.json()["status"] == "in_progress"

    # Non-assigned operator cannot release -> 403
    forbidden_release = await client.post(
        f"/api/operator/tickets/{ticket_id}/release",
        json={},
        headers=_auth(operator2["token"]),
    )
    assert forbidden_release.status_code == 403

    # Release back to queue
    released = await client.post(
        f"/api/operator/tickets/{ticket_id}/release",
        json={"note": "Need reassignment"},
        headers=_auth(operator["token"]),
    )
    assert released.status_code == 200
    assert released.json()["status"] == "registered"
    assert released.json()["assigned_to"] is None

    assign_row = await db_session.execute(
        text(
            "SELECT assigned_to, assigned_by, ended_at "
            "FROM ticket_assignments WHERE ticket_id = :tid"
        ),
        {"tid": ticket_id},
    )
    assert assign_row.one() == (None, None, None)

    # Re-claim and resolve
    await client.post(
        f"/api/operator/tickets/{ticket_id}/assign",
        json={},
        headers=_auth(operator["token"]),
    )
    resolved = await client.post(
        f"/api/operator/tickets/{ticket_id}/resolve",
        json={"note": "Fixed"},
        headers=_auth(operator["token"]),
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "resolved"
    assert resolved.json()["closed_at"] is not None
    assert resolved.json()["assigned_to"]["id"] == operator["id"]

    ended_row = await db_session.execute(
        text("SELECT ended_at FROM ticket_assignments WHERE ticket_id = :tid"),
        {"tid": ticket_id},
    )
    assert ended_row.scalar_one() is not None

    # Guards after resolved -> 409
    assert (
        await client.post(
            f"/api/operator/tickets/{ticket_id}/resolve",
            json={},
            headers=_auth(operator["token"]),
        )
    ).status_code == 409
    assert (
        await client.post(
            f"/api/operator/tickets/{ticket_id}/release",
            json={},
            headers=_auth(operator["token"]),
        )
    ).status_code == 409
    assert (
        await client.patch(
            f"/api/operator/tickets/{ticket_id}/status",
            json={"new_status": "waiting_for_student"},
            headers=_auth(operator["token"]),
        )
    ).status_code == 409


# ===========================================================================
# MESSAGES & GUARDS
# ===========================================================================


@pytest.mark.asyncio
async def test_operator_messages_public_internal_and_guards(
    client, db_session, student, operator, category, routed_ticket
):
    from src.modules.catalog.models import Department, DepartmentMember

    ticket_id = routed_ticket["id"]

    operator2 = await _register_and_login(
        client,
        db_session,
        "operator_msg2",
        "operator_msg2@example.com",
        role_name="operator",
    )
    dept_row = await db_session.execute(
        text(
            "SELECT department_id FROM ticket_assignments WHERE ticket_id = :tid"
        ),
        {"tid": ticket_id},
    )
    dept_id = dept_row.scalar_one()
    db_session.add(
        DepartmentMember(department_id=dept_id, user_id=operator2["id"])
    )
    await db_session.flush()

    # Claim
    await client.post(
        f"/api/operator/tickets/{ticket_id}/assign",
        json={},
        headers=_auth(operator["token"]),
    )

    # Blank message -> 422
    blank = await client.post(
        f"/api/operator/tickets/{ticket_id}/messages",
        json={"body": "   ", "is_internal": False},
        headers=_auth(operator["token"]),
    )
    assert blank.status_code == 422

    # Unassigned operator -> 403
    forbidden = await client.post(
        f"/api/operator/tickets/{ticket_id}/messages",
        json={"body": "Unauthorized note", "is_internal": True},
        headers=_auth(operator2["token"]),
    )
    assert forbidden.status_code == 403

    before_updated = (
        await client.get(
            f"/api/operator/tickets/{ticket_id}",
            headers=_auth(operator["token"]),
        )
    ).json()["updated_at"]

    # Post internal + public
    internal = await client.post(
        f"/api/operator/tickets/{ticket_id}/messages",
        json={"body": "Internal triage note", "is_internal": True},
        headers=_auth(operator["token"]),
    )
    assert internal.status_code == 201
    assert internal.json()["is_internal"] is True

    public = await client.post(
        f"/api/operator/tickets/{ticket_id}/messages",
        json={"body": "Public reply to student", "is_internal": False},
        headers=_auth(operator["token"]),
    )
    assert public.status_code == 201
    assert public.json()["is_internal"] is False

    after_updated = (
        await client.get(
            f"/api/operator/tickets/{ticket_id}",
            headers=_auth(operator["token"]),
        )
    ).json()["updated_at"]
    assert after_updated >= before_updated

    # Operator thread includes both
    thread = await client.get(
        f"/api/operator/tickets/{ticket_id}/messages",
        headers=_auth(operator["token"]),
    )
    assert thread.status_code == 200
    assert [(m["body"], m["is_internal"]) for m in thread.json()] == [
        ("Internal triage note", True),
        ("Public reply to student", False),
    ]

    # Foreign department messages -> 404
    other_dept = Department(name="Sports", description="Sports")
    db_session.add(other_dept)
    await db_session.flush()
    foreign_ticket = await _create_ticket_in_department(
        client,
        db_session,
        student=student,
        category_id=category["id"],
        department_id=other_dept.id,
    )
    assert (
        await client.get(
            f"/api/operator/tickets/{foreign_ticket['id']}/messages",
            headers=_auth(operator["token"]),
        )
    ).status_code == 404

    # Resolve -> posting message returns 409
    await client.post(
        f"/api/operator/tickets/{ticket_id}/resolve",
        json={},
        headers=_auth(operator["token"]),
    )
    after_resolve = await client.post(
        f"/api/operator/tickets/{ticket_id}/messages",
        json={"body": "Too late", "is_internal": False},
        headers=_auth(operator["token"]),
    )
    assert after_resolve.status_code == 409