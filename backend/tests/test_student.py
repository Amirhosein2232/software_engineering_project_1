"""Student module: own-data isolation, messaging, closing, internal-note leak."""

import pytest
from tests.conftest import _auth


@pytest.mark.asyncio
async def test_student_can_create_ticket(client, student):
    r = await client.post(
        "/student/tickets",
        json={"title": "Cannot login to portal", "description": "Password reset fails"},
        headers=_auth(student["token"]),
    )
    assert r.status_code in (200, 201), r.text
    body = r.json()
    assert body["title"] == "Cannot login to portal"
    assert body.get("status", "new").lower() in ("new", "open")


@pytest.mark.asyncio
async def test_student_sees_only_own_tickets(client, student, student2, ticket):
    r = await client.get("/student/tickets", headers=_auth(student2["token"]))
    assert r.status_code == 200
    ids = [t["id"] for t in r.json()] if isinstance(r.json(), list) else \
          [t["id"] for t in r.json().get("items", [])]
    assert ticket["id"] not in ids


@pytest.mark.asyncio
async def test_student_cannot_read_foreign_ticket(client, student2, ticket):
    r = await client.get(
        f"/student/tickets/{ticket['id']}", headers=_auth(student2["token"])
    )
    assert r.status_code in (403, 404)


@pytest.mark.asyncio
async def test_student_cannot_read_internal_notes(client, student, operator, ticket):
    # operator writes an internal note
    r = await client.post(
        f"/operator/tickets/{ticket['id']}/messages",
        json={"body": "internal: user is a known spammer", "is_internal": True},
        headers=_auth(operator["token"]),
    )
    if r.status_code in (403, 404):
        pytest.skip("operator endpoints not implemented yet")

    # student must never see it
    r = await client.get(
        f"/student/tickets/{ticket['id']}/messages", headers=_auth(student["token"])
    )
    assert r.status_code == 200
    bodies = [m.get("body") for m in r.json()]
    assert "internal: user is a known spammer" not in bodies


@pytest.mark.asyncio
async def test_student_can_close_own_ticket(client, student, ticket):
    r = await client.patch(
        f"/student/tickets/{ticket['id']}",
        json={"status": "Closed"},
        headers=_auth(student["token"]),
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"].lower() == "closed"


@pytest.mark.asyncio
async def test_student_cannot_close_foreign_ticket(client, student2, ticket):
    r = await client.patch(
        f"/student/tickets/{ticket['id']}",
        json={"status": "Closed"},
        headers=_auth(student2["token"]),
    )
    assert r.status_code in (403, 404)
