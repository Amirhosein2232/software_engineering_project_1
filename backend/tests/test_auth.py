"""Auth: register / login / refresh / bad credentials."""

import pytest
from tests.conftest import _auth


@pytest.mark.asyncio
async def test_register_and_login(client):
    payload = {
        "username": "ali_test",
        "email": "ali_test@test.local",
        "password": "StrongPass1234",
        "full_name": "Ali Test",
    }
    r = await client.post("/auth/register", json=payload)
    assert r.status_code in (200, 201), r.text

    r = await client.post(
        "/auth/login",
        data={"username": payload["username"], "password": payload["password"]},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert "access_token" in body
    assert body.get("token_type", "bearer").lower() == "bearer"


@pytest.mark.asyncio
async def test_login_wrong_password(client, student):
    r = await client.post(
        "/auth/login",
        data={"username": student["username"], "password": "totally-wrong"},
    )
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_protected_route_without_token(client):
    r = await client.get("/student/tickets")
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_protected_route_with_garbage_token(client):
    r = await client.get("/student/tickets", headers=_auth("not.a.jwt"))
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_duplicate_username_rejected(client, student):
    r = await client.post(
        "/auth/register",
        json={
            "username": student["username"],
            "email": "other@test.local",
            "password": "StrongPass1234",
            "full_name": "Dup",
        },
    )
    assert r.status_code in (400, 409)


@pytest.mark.asyncio
async def test_refresh_token_flow(client, student):
    r = await client.post(
        "/auth/login",
        data={"username": student["username"], "password": student["password"]},
    )
    refresh = r.json().get("refresh_token")
    if not refresh:
        pytest.skip("refresh token not returned by /auth/login")

    r = await client.post("/auth/refresh", json={"refresh_token": refresh})
    assert r.status_code == 200, r.text
    assert "access_token" in r.json()
