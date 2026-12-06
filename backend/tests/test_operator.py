"""Operator module: queue visibility, claim, message, status, resolve."""

import asyncio
import pytest
from tests.conftest import _auth


@pytest.mark.asyncio
async def test_operator_sees_department_queue(client, operator, routed_ticket):
    r = await client.get("/operator/tickets", headers=_auth(operator["token"]))
    assert r.status_code == 200, r.text
    ids = [t["id"] for t in r.json()["items"]]
    assert routed_ticket["id"] in ids


@pytest.mark.asyncio
async def test_operator_can_claim_and_reply(client, operator, routed_ticket, student):
    # Claim
    r = await client.post(
        f"/operator/tickets/{routed_ticket['id']}/assign",
        json={},
        headers=_auth(operator["token"]),
    )
    assert r.status_code in (200, 201), r.text
    assert r.json()["assigned_to"]["id"] == operator["id"]
    assert r.json()["status"] == "in_progress"

    # Post public reply
    r = await client.post(
        f"/operator/tickets/{routed_ticket['id']}/messages",
        json={"body": "We are looking into it.", "is_internal": False},
        headers=_auth(operator["token"]),
    )
    assert r.status_code in (200, 201), r.text

    # Student sees it
    r = await client.get(
        f"/student/tickets/{routed_ticket['id']}/messages",
        headers=_auth(student["token"]),
    )
    assert r.status_code == 200
    assert any(m["body"] == "We are looking into it." for m in r.json())


@pytest.mark.asyncio
async def test_operator_can_change_status(client, operator, routed_ticket):
    # Must claim first
    await client.post(
        f"/operator/tickets/{routed_ticket['id']}/assign",
        json={},
        headers=_auth(operator["token"]),
    )
    r = await client.patch(
        f"/operator/tickets/{routed_ticket['id']}/status",
        json={"new_status": "waiting_for_student"},
        headers=_auth(operator["token"]),
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "waiting_for_student"


@pytest.mark.asyncio
async def test_race_condition_only_one_operator_wins(
    client, operator, routed_ticket
):
    """Two concurrent claims — exactly one 2xx, one 409."""
    async def claim():
        return await client.post(
            f"/operator/tickets/{routed_ticket['id']}/assign",
            json={},
            headers=_auth(operator["token"]),
        )

    r1, r2 = await asyncio.gather(claim(), claim())
    codes = sorted([r1.status_code, r2.status_code])
    assert codes[0] in (200, 201), (r1.text, r2.text)
    assert codes[1] == 409, f"expected 409 on double-claim, got {codes}"


@pytest.mark.asyncio
async def test_resolved_ticket_rejects_new_messages(client, operator, routed_ticket):
    # Claim + resolve
    await client.post(
        f"/operator/tickets/{routed_ticket['id']}/assign",
        json={},
        headers=_auth(operator["token"]),
    )
    r = await client.post(
        f"/operator/tickets/{routed_ticket['id']}/resolve",
        json={},
        headers=_auth(operator["token"]),
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "resolved"

    r = await client.post(
        f"/operator/tickets/{routed_ticket['id']}/messages",
        json={"body": "late reply", "is_internal": False},
        headers=_auth(operator["token"]),
    )
    assert r.status_code == 409