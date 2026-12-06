"""Operator module: queue visibility, assignment, internal notes, race condition."""

import asyncio
import pytest
from tests.conftest import _auth


@pytest.mark.asyncio
async def test_operator_sees_department_queue(client, operator):
    r = await client.get("/operator/tickets", headers=_auth(operator["token"]))
    assert r.status_code == 200, r.text


@pytest.mark.asyncio
async def test_operator_can_post_public_reply(client, operator, ticket, student):
    r = await client.post(
        f"/operator/tickets/{ticket['id']}/messages",
        json={"body": "We are looking into it.", "is_internal": False},
        headers=_auth(operator["token"]),
    )
    assert r.status_code in (200, 201), r.text

    # student must see the public reply
    r = await client.get(
        f"/student/tickets/{ticket['id']}/messages", headers=_auth(student["token"])
    )
    assert r.status_code == 200
    assert any(m.get("body") == "We are looking into it." for m in r.json())


@pytest.mark.asyncio
async def test_operator_can_change_status(client, operator, ticket):
    r = await client.patch(
        f"/operator/tickets/{ticket['id']}",
        json={"status": "In Progress"},
        headers=_auth(operator["token"]),
    )
    assert r.status_code == 200, r.text


@pytest.mark.asyncio
async def test_race_condition_only_one_operator_wins(client, operator, ticket):
    """
    Two concurrent 'assign to me' requests must not both succeed.
    Exactly one gets 200/201; the other must get 409 Conflict.
    """
    async def assign():
        return await client.post(
            f"/operator/tickets/{ticket['id']}/assign",
            headers=_auth(operator["token"]),
        )

    r1, r2 = await asyncio.gather(assign(), assign())
    codes = sorted([r1.status_code, r2.status_code])
    assert codes[0] in (200, 201), (r1.text, r2.text)
    assert codes[1] == 409, f"expected 409 on double-assign, got {codes}"


@pytest.mark.asyncio
async def test_closed_ticket_rejects_new_messages(client, operator, ticket):
    await client.patch(
        f"/operator/tickets/{ticket['id']}",
        json={"status": "Closed"},
        headers=_auth(operator["token"]),
    )
    r = await client.post(
        f"/operator/tickets/{ticket['id']}/messages",
        json={"body": "late reply", "is_internal": False},
        headers=_auth(operator["token"]),
    )
    assert r.status_code in (400, 409)
