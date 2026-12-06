"""Student module: own-data isolation, messaging, internal-note leak."""

import pytest
from tests.conftest import _auth


@pytest.mark.asyncio
async def test_student_can_create_ticket(client, student, category):
    r = await client.post(
        "/student/tickets",
        json={
            "title": "Cannot login to portal",
            "description": "Password reset fails from the mobile app too.",
            "category_id": category["id"],
        },
        headers=_auth(student["token"]),
    )
    assert r.status_code in (200, 201), r.text
    body = r.json()
    assert body["title"] == "Cannot login to portal"
    assert body["status"] == "registered"


@pytest.mark.asyncio
async def test_student_sees_only_own_tickets(client, student, student2, category):
    # student2 creates their own ticket
    r = await client.post(
        "/student/tickets",
        json={
            "title": "student2's ticket",
            "description": "A different issue entirely.",
            "category_id": category["id"],
        },
        headers=_auth(student2["token"]),
    )
    student2_ticket = r.json()

    # student1 lists — must not see student2's ticket
    r = await client.get("/student/tickets", headers=_auth(student["token"]))
    ids = [t["id"] for t in r.json()["items"]]
    assert student2_ticket["id"] not in ids


@pytest.mark.asyncio
async def test_student_cannot_read_foreign_ticket(client, student, student2, category):
    r = await client.post(
        "/student/tickets",
        json={
            "title": "Private",
            "description": "Only for the creator to see.",
            "category_id": category["id"],
        },
        headers=_auth(student2["token"]),
    )
    foreign = r.json()

    r = await client.get(
        f"/student/tickets/{foreign['id']}",
        headers=_auth(student["token"]),
    )
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_student_cannot_read_internal_notes(
    client, student, operator, routed_ticket
):
    # Operator claims the ticket and posts an internal note
    await client.post(
        f"/operator/tickets/{routed_ticket['id']}/assign",
        json={},
        headers=_auth(operator["token"]),
    )
    r = await client.post(
        f"/operator/tickets/{routed_ticket['id']}/messages",
        json={"body": "internal: user is a known spammer", "is_internal": True},
        headers=_auth(operator["token"]),
    )
    assert r.status_code in (200, 201), r.text

    # Student must never see it
    r = await client.get(
        f"/student/tickets/{routed_ticket['id']}/messages",
        headers=_auth(student["token"]),
    )
    assert r.status_code == 200
    bodies = [m["body"] for m in r.json()]
    assert "internal: user is a known spammer" not in bodies


@pytest.mark.asyncio
async def test_student_can_edit_own_ticket_before_pickup(
    client, student, category
):
    r = await client.post(
        "/student/tickets",
        json={
            "title": "Original",
            "description": "Original description here.",
            "category_id": category["id"],
        },
        headers=_auth(student["token"]),
    )
    ticket_id = r.json()["id"]

    r = await client.patch(
        f"/student/tickets/{ticket_id}",
        json={"title": "Updated"},
        headers=_auth(student["token"]),
    )
    assert r.status_code == 200, r.text
    assert r.json()["title"] == "Updated"


@pytest.mark.asyncio
async def test_student_cannot_edit_foreign_ticket(client, student, student2, category):
    r = await client.post(
        "/student/tickets",
        json={
            "title": "student2's",
            "description": "Private description here.",
            "category_id": category["id"],
        },
        headers=_auth(student2["token"]),
    )
    foreign_id = r.json()["id"]

    r = await client.patch(
        f"/student/tickets/{foreign_id}",
        json={"title": "hacked"},
        headers=_auth(student["token"]),
    )
    assert r.status_code == 404