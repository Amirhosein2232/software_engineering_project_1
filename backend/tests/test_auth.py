"""Auth: signup + login + refresh + bad credentials."""

import pytest
from tests.conftest import _auth


@pytest.mark.asyncio
async def test_signup_and_login(client):
    from src.modules.auth.service import _otp_key
    from src.shared.redis_client import redis_client

    email = "ali_test@example.com"
    await redis_client.delete(
        _otp_key("signup", "email", email),
        f"otp:cooldown:signup:email:{email}",
    )

    resp = await client.post("/api/auth/request_otp/signup/email", json={"email": email})
    assert resp.status_code == 200, f"OTP request failed: {resp.status_code} {resp.text}"

    otp = await redis_client.get(_otp_key("signup", "email", email))
    assert otp, "OTP was not stored in Redis"

    r = await client.post(
        "/api/auth/sign_up/email",
        json={
            "username": "ali_test",
            "email": email,
            "password": "StrongPass1234",
            "otp_code": otp,
            "full_name": "Ali Test",
        },
    )
    assert r.status_code in (200, 201), r.text
    assert "access_token" in r.json()

    r = await client.post(
        "/api/auth/login",
        json={"username": "ali_test", "password": "StrongPass1234"},
    )
    assert r.status_code == 200, r.text
    assert "access_token" in r.json()


@pytest.mark.asyncio
async def test_login_wrong_password(client, student):
    r = await client.post(
        "/api/auth/login",
        json={"username": student["username"], "password": "wrong-pass"},
    )
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_protected_route_without_token(client):
    r = await client.get("/api/student/tickets")
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_protected_route_with_garbage_token(client):
    r = await client.get("/api/student/tickets", headers=_auth("not.a.jwt"))
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_duplicate_username_rejected(client, student):
    from src.modules.auth.service import _otp_key
    from src.shared.redis_client import redis_client

    email = "other@example.com"
    await redis_client.delete(
        _otp_key("signup", "email", email),
        f"otp:cooldown:signup:email:{email}",
    )

    await client.post("/api/auth/request_otp/signup/email", json={"email": email})
    otp = await redis_client.get(_otp_key("signup", "email", email))

    r = await client.post(
        "/api/auth/sign_up/email",
        json={
            "username": student["username"],
            "email": email,
            "password": "StrongPass1234",
            "otp_code": otp,
        },
    )
    assert r.status_code in (400, 409)


@pytest.mark.asyncio
async def test_refresh_token_flow(client, student):
    r = await client.post(
        "/api/auth/login",
        json={"username": student["username"], "password": student["password"]},
    )
    assert r.status_code == 200
    assert "access_token" in r.json()
    assert "refresh_token" in r.cookies

    r = await client.post("/api/auth/refresh-token")
    assert r.status_code == 200, r.text
    assert "access_token" in r.json()
    assert "refresh_token" in r.cookies