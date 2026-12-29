"""Student module: categories, ticket CRUD, isolation, messaging & guards."""

import re
from datetime import datetime

import pytest
from sqlalchemy import text

from src.modules.tickets.models import Message
from tests.conftest import _auth


# ===========================================================================
# CATEGORIES
# ===========================================================================


@pytest.mark.asyncio
async def test_student_list_categories_empty_and_sorted(client, student, db_session):
    empty = await client.get(
        "/api/student/categories", headers=_auth(student["token"])
    )
    assert empty.status_code == 200, empty.text
    assert empty.json() == []

    from src.modules.catalog.models import Category

    db_session.add_all(
        [
            Category(name="Portal", description="Portal issues"),
            Category(name="Dormitory", description="Housing"),
            Category(name="Exams", description="Exam schedule"),
        ]
    )
    await db_session.flush()

    res = await client.get(
        "/api/student/categories", headers=_auth(student["token"])
    )
    assert res.status_code == 200, res.text
    names = [c["name"] for c in res.json()]
    assert names == sorted(names)


# ===========================================================================
# TICKETS - CREATE, LIST, DETAIL
# ===========================================================================


@pytest.mark.asyncio
async def test_student_create_ticket_and_validation(client, student, category):
    # Invalid category -> 404
    missing_cat = await client.post(
        "/api/student/tickets",
        json={
            "title": "Valid Title",
            "description": "Valid description with enough characters.",
            "category_id": 999999,
        },
        headers=_auth(student["token"]),
    )
    assert missing_cat.status_code == 404

    # Blank / short fields -> 422
    for bad_payload in (
        {
            "title": "   ",
            "description": "Valid description with enough characters.",
            "category_id": category["id"],
        },
        {
            "title": "Hi",
            "description": "Valid description with enough characters.",
            "category_id": category["id"],
        },
        {
            "title": "Valid Title",
            "description": "short",
            "category_id": category["id"],
        },
        {
            "title": "Valid Title",
            "description": "Valid description with enough characters.",
            "category_id": 0,
        },
    ):
        bad = await client.post(
            "/api/student/tickets",
            json=bad_payload,
            headers=_auth(student["token"]),
        )
        assert bad.status_code == 422

    # Valid creation
    r = await client.post(
        "/api/student/tickets",
        json={
            "title": "  Cannot login to portal  ",
            "description": "  Password reset fails from the mobile app too.  ",
            "category_id": category["id"],
        },
        headers=_auth(student["token"]),
    )
    assert r.status_code == 201, r.text
    data = r.json()
    assert data["title"] == "Cannot login to portal"
    assert data["description"] == "Password reset fails from the mobile app too."
    assert data["status"] == "registered"
    assert data["creator_id"] == student["id"]
    assert data["category_id"] == category["id"]
    assert data["category_name"] == category["name"]
    assert re.match(r"^T-\d{8}-[0-9A-F]{6}$", data["tracking_number"])


@pytest.mark.asyncio
async def test_student_list_pagination_filters_and_isolation(
    client, student, student2, category, db_session
):
    from src.modules.catalog.models import Category

    other_cat = Category(name="Network", description="Wi-Fi and VPN")
    db_session.add(other_cat)
    await db_session.flush()

    # Ticket belonging to student2 (must never appear in student's list)
    r_other = await client.post(
        "/api/student/tickets",
        json={
            "title": "student2 ticket",
            "description": "A different issue entirely.",
            "category_id": category["id"],
        },
        headers=_auth(student2["token"]),
    )
    assert r_other.status_code == 201
    foreign_id = r_other.json()["id"]

    # Create 3 tickets for student
    created_ids = []
    for idx in range(3):
        resp = await client.post(
            "/api/student/tickets",
            json={
                "title": f"Student Ticket {idx}",
                "description": "Description for pagination testing.",
                "category_id": category["id"] if idx < 2 else other_cat.id,
            },
            headers=_auth(student["token"]),
        )
        assert resp.status_code == 201
        created_ids.append(resp.json()["id"])

    # Mark one ticket as resolved via DB to test status filter
    await db_session.execute(
        text("UPDATE tickets SET status = 'resolved' WHERE id = :tid"),
        {"tid": created_ids[0]},
    )
    await db_session.flush()

    # Page 1, size 2 -> ordered newest first (id DESC)
    page1 = await client.get(
        "/api/student/tickets",
        params={"page": 1, "size": 2},
        headers=_auth(student["token"]),
    )
    assert page1.status_code == 200, page1.text
    p1_data = page1.json()
    assert p1_data["total"] == 3
    assert p1_data["pages"] == 2
    assert len(p1_data["items"]) == 2
    assert p1_data["items"][0]["id"] > p1_data["items"][1]["id"]
    ids_on_page1 = [t["id"] for t in p1_data["items"]]
    assert foreign_id not in ids_on_page1

    # Filter by status
    resolved_only = await client.get(
        "/api/student/tickets",
        params={"status": "resolved"},
        headers=_auth(student["token"]),
    )
    assert resolved_only.status_code == 200
    assert [t["id"] for t in resolved_only.json()["items"]] == [created_ids[0]]

    # Filter by category_id
    cat_filtered = await client.get(
        "/api/student/tickets",
        params={"category_id": other_cat.id},
        headers=_auth(student["token"]),
    )
    assert cat_filtered.status_code == 200
    assert [t["id"] for t in cat_filtered.json()["items"]] == [created_ids[2]]

    # Combined filter: status + category_id
    combined_filtered = await client.get(
        "/api/student/tickets",
        params={"status": "registered", "category_id": other_cat.id},
        headers=_auth(student["token"]),
    )
    assert combined_filtered.status_code == 200
    assert [t["id"] for t in combined_filtered.json()["items"]] == [created_ids[2]]


@pytest.mark.asyncio
async def test_student_get_ticket_detail_and_foreign_404(
    client, student, student2, category
):
    own_resp = await client.post(
        "/api/student/tickets",
        json={
            "title": "Own Ticket",
            "description": "Details of my own ticket.",
            "category_id": category["id"],
        },
        headers=_auth(student["token"]),
    )
    own_id = own_resp.json()["id"]

    own_detail = await client.get(
        f"/api/student/tickets/{own_id}", headers=_auth(student["token"])
    )
    assert own_detail.status_code == 200
    detail_json = own_detail.json()
    assert detail_json["id"] == own_id
    assert detail_json["category_id"] == category["id"]
    assert detail_json["category_name"] == category["name"]
    assert detail_json["status"] == "registered"

    foreign_resp = await client.post(
        "/api/student/tickets",
        json={
            "title": "Private",
            "description": "Only for student2.",
            "category_id": category["id"],
        },
        headers=_auth(student2["token"]),
    )
    foreign_id = foreign_resp.json()["id"]

    forbidden_read = await client.get(
        f"/api/student/tickets/{foreign_id}", headers=_auth(student["token"])
    )
    assert forbidden_read.status_code == 404

    missing_read = await client.get(
        "/api/student/tickets/999999", headers=_auth(student["token"])
    )
    assert missing_read.status_code == 404


# ===========================================================================
# TICKETS - UPDATE & DELETE GUARDS
# ===========================================================================


@pytest.mark.asyncio
async def test_student_update_ticket_success_guards_and_404(
    client, student, student2, category, db_session
):
    # Empty PATCH -> 422
    created = await client.post(
        "/api/student/tickets",
        json={
            "title": "Original",
            "description": "Original description here.",
            "category_id": category["id"],
        },
        headers=_auth(student["token"]),
    )
    ticket_id = created.json()["id"]

    empty_patch = await client.patch(
        f"/api/student/tickets/{ticket_id}",
        json={},
        headers=_auth(student["token"]),
    )
    assert empty_patch.status_code == 422

    null_title = await client.patch(
        f"/api/student/tickets/{ticket_id}",
        json={"title": None},
        headers=_auth(student["token"]),
    )
    assert null_title.status_code == 422

    # Valid edit while registered -> 200
    patched = await client.patch(
        f"/api/student/tickets/{ticket_id}",
        json={"title": "Updated Title"},
        headers=_auth(student["token"]),
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["title"] == "Updated Title"

    # Foreign edit -> 404
    foreign = await client.post(
        "/api/student/tickets",
        json={
            "title": "student2 ticket",
            "description": "Private description here.",
            "category_id": category["id"],
        },
        headers=_auth(student2["token"]),
    )
    foreign_patch = await client.patch(
        f"/api/student/tickets/{foreign.json()['id']}",
        json={"title": "Hacked"},
        headers=_auth(student["token"]),
    )
    assert foreign_patch.status_code == 404

    # Locked once not in registered -> 400
    for locked_status in ("in_progress", "waiting_for_student", "resolved"):
        await db_session.execute(
            text("UPDATE tickets SET status = :st WHERE id = :tid"),
            {"st": locked_status, "tid": ticket_id},
        )
        await db_session.flush()

        locked_patch = await client.patch(
            f"/api/student/tickets/{ticket_id}",
            json={"title": "Should Fail"},
            headers=_auth(student["token"]),
        )
        assert locked_patch.status_code == 400


@pytest.mark.asyncio
async def test_student_delete_ticket_success_guards_and_404(
    client, student, student2, category, db_session
):
    created = await client.post(
        "/api/student/tickets",
        json={
            "title": "Deletable Ticket",
            "description": "Will be deleted while registered.",
            "category_id": category["id"],
        },
        headers=_auth(student["token"]),
    )
    ticket_id = created.json()["id"]

    # Foreign delete -> 404
    foreign = await client.post(
        "/api/student/tickets",
        json={
            "title": "Foreign Delete",
            "description": "Cannot be deleted by another student.",
            "category_id": category["id"],
        },
        headers=_auth(student2["token"]),
    )
    foreign_del = await client.delete(
        f"/api/student/tickets/{foreign.json()['id']}",
        headers=_auth(student["token"]),
    )
    assert foreign_del.status_code == 404

    # Non-registered ticket cannot be deleted -> 400
    for locked_status in ("in_progress", "waiting_for_student", "resolved"):
        await db_session.execute(
            text("UPDATE tickets SET status = :st WHERE id = :tid"),
            {"st": locked_status, "tid": ticket_id},
        )
        await db_session.flush()
        locked_del = await client.delete(
            f"/api/student/tickets/{ticket_id}",
            headers=_auth(student["token"]),
        )
        assert locked_del.status_code == 400

    # Back to registered -> 204
    await db_session.execute(
        text("UPDATE tickets SET status = 'registered' WHERE id = :tid"),
        {"tid": ticket_id},
    )
    await db_session.flush()
    deleted = await client.delete(
        f"/api/student/tickets/{ticket_id}",
        headers=_auth(student["token"]),
    )
    assert deleted.status_code == 204

    after = await client.get(
        f"/api/student/tickets/{ticket_id}", headers=_auth(student["token"])
    )
    assert after.status_code == 404


# ===========================================================================
# MESSAGES & INTERNAL NOTE ISOLATION
# ===========================================================================


@pytest.mark.asyncio
async def test_student_messages_status_guards_and_internal_note_isolation(
    client, student, student2, operator, routed_ticket, db_session
):
    ticket_id = routed_ticket["id"]

    # Cannot post while registered -> 400
    blocked_reg = await client.post(
        f"/api/student/tickets/{ticket_id}/messages",
        json={"body": "Too early"},
        headers=_auth(student["token"]),
    )
    assert blocked_reg.status_code == 400

    # Claim as operator and post both internal and public messages
    await client.post(
        f"/api/operator/tickets/{ticket_id}/assign",
        json={},
        headers=_auth(operator["token"]),
    )
    internal = await client.post(
        f"/api/operator/tickets/{ticket_id}/messages",
        json={"body": "internal: user is a known spammer", "is_internal": True},
        headers=_auth(operator["token"]),
    )
    assert internal.status_code in (200, 201), internal.text

    public_op = await client.post(
        f"/api/operator/tickets/{ticket_id}/messages",
        json={"body": "Please share a screenshot."},
        headers=_auth(operator["token"]),
    )
    assert public_op.status_code in (200, 201), public_op.text

    # Blank body -> 422
    blank_msg = await client.post(
        f"/api/student/tickets/{ticket_id}/messages",
        json={"body": "   "},
        headers=_auth(student["token"]),
    )
    assert blank_msg.status_code == 422

    # Capture updated_at before posting the reply
    before_detail = await client.get(
        f"/api/student/tickets/{ticket_id}", headers=_auth(student["token"])
    )
    before_updated_at = before_detail.json()["updated_at"]

    # Valid reply while in_progress -> 201
    reply = await client.post(
        f"/api/student/tickets/{ticket_id}/messages",
        json={"body": "Here are the details."},
        headers=_auth(student["token"]),
    )
    assert reply.status_code == 201, reply.text

    # updated_at must not go backwards (message post touches it)
    after_detail = await client.get(
        f"/api/student/tickets/{ticket_id}", headers=_auth(student["token"])
    )
    assert datetime.fromisoformat(
        after_detail.json()["updated_at"]
    ) >= datetime.fromisoformat(before_updated_at)

    # Switch to waiting_for_student -> student can still reply
    await db_session.execute(
        text("UPDATE tickets SET status = 'waiting_for_student' WHERE id = :tid"),
        {"tid": ticket_id},
    )
    await db_session.flush()

    waiting_reply = await client.post(
        f"/api/student/tickets/{ticket_id}/messages",
        json={"body": "Replying while waiting for student."},
        headers=_auth(student["token"]),
    )
    assert waiting_reply.status_code == 201, waiting_reply.text

    # Verify DB has internal note, but student GET never leaks it
    db_msgs = await db_session.execute(
        text("SELECT is_internal FROM messages WHERE ticket_id = :tid"),
        {"tid": ticket_id},
    )
    assert any(row[0] is True for row in db_msgs.fetchall())

    msgs = await client.get(
        f"/api/student/tickets/{ticket_id}/messages",
        headers=_auth(student["token"]),
    )
    assert msgs.status_code == 200
    bodies = [m["body"] for m in msgs.json()]
    assert "internal: user is a known spammer" not in bodies
    assert bodies == [
        "Please share a screenshot.",
        "Here are the details.",
        "Replying while waiting for student.",
    ]

    # Foreign student cannot read messages -> 404
    foreign_msgs = await client.get(
        f"/api/student/tickets/{ticket_id}/messages",
        headers=_auth(student2["token"]),
    )
    assert foreign_msgs.status_code == 404

    # Cannot post when resolved -> 400
    await client.post(
        f"/api/operator/tickets/{ticket_id}/resolve",
        json={},
        headers=_auth(operator["token"]),
    )
    after_resolve = await client.post(
        f"/api/student/tickets/{ticket_id}/messages",
        json={"body": "After close"},
        headers=_auth(student["token"]),
    )
    assert after_resolve.status_code == 400