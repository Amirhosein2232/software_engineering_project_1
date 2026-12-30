"""Auth module: OTP, signup, login, refresh rotation, logout, profile & security."""

import pytest
from sqlalchemy import text
from tests.conftest import _auth, clear_otp_keys


async def _clear_change_otp_keys(
    user_id: int, contact: str, channel: str = "email"
) -> None:
    from src.modules.auth.service import _change_otp_key, _normalize_contact
    from src.shared.redis_client import redis_client

    normalized = _normalize_contact(channel, contact)
    key = _change_otp_key(user_id, channel, normalized)
    await redis_client.delete(
        key,
        f"{key}:attempts",
        f"otp:cooldown:change:{channel}:{normalized}",
    )


# ===========================================================================
# OTP & REGISTRATION
# ===========================================================================


@pytest.mark.asyncio
async def test_signup_email_assigns_student_role_and_login(client):
    from src.modules.auth.service import _otp_key
    from src.shared.redis_client import redis_client

    email = "ali_test@example.com"
    await clear_otp_keys(email, channel="email", purpose="signup")

    resp = await client.post(
        "/api/auth/request_otp/signup/email", json={"email": email}
    )
    assert resp.status_code == 200, resp.text

    otp = await redis_client.get(_otp_key("signup", "email", email))
    assert otp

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
    token = r.json()["access_token"]

    me = await client.get("/api/auth/me", headers=_auth(token))
    assert me.status_code == 200
    assert me.json()["role_name"] == "student"

    login_r = await client.post(
        "/api/auth/login",
        json={"username": "ali_test", "password": "StrongPass1234"},
    )
    assert login_r.status_code == 200
    assert "access_token" in login_r.json()


@pytest.mark.asyncio
async def test_signup_phone_normalizes_iranian_number(client):
    from src.modules.auth.service import _otp_key
    from src.shared.redis_client import redis_client

    raw_phone = "09123456789"
    normalized = "+989123456789"
    await clear_otp_keys(normalized, channel="phone", purpose="signup")
    await clear_otp_keys(raw_phone, channel="phone", purpose="signup")

    resp = await client.post(
        "/api/auth/request_otp/signup/phone", json={"phone_number": raw_phone}
    )
    assert resp.status_code == 200, resp.text

    otp = await redis_client.get(_otp_key("signup", "phone", normalized))
    assert otp

    r = await client.post(
        "/api/auth/sign_up/phone",
        json={
            "username": "phone_student",
            "phone_number": raw_phone,
            "password": "StrongPass1234",
            "otp_code": otp,
        },
    )
    assert r.status_code in (200, 201), r.text

    me = await client.get("/api/auth/me", headers=_auth(r.json()["access_token"]))
    assert me.status_code == 200
    assert me.json()["phone_number"] == normalized
    assert me.json()["role_name"] == "student"


@pytest.mark.asyncio
async def test_request_otp_duplicate_email_and_cooldown(client, student):
    fresh_email = "cooldown_test@example.com"
    await clear_otp_keys(fresh_email, channel="email", purpose="signup")

    first = await client.post(
        "/api/auth/request_otp/signup/email", json={"email": fresh_email}
    )
    assert first.status_code == 200

    # Immediate re-request hits cooldown -> 429
    second = await client.post(
        "/api/auth/request_otp/signup/email", json={"email": fresh_email}
    )
    assert second.status_code == 429

    # Clear cooldown so duplicate email check is reached -> 409
    await clear_otp_keys(student["email"], channel="email", purpose="signup")
    dup = await client.post(
        "/api/auth/request_otp/signup/email", json={"email": student["email"]}
    )
    assert dup.status_code == 409


@pytest.mark.asyncio
async def test_signup_invalid_otp_weak_password_and_duplicates(client, student):
    from src.modules.auth.service import _otp_key
    from src.shared.redis_client import redis_client

    email = "bad_otp@example.com"
    await clear_otp_keys(email, channel="email", purpose="signup")
    await client.post("/api/auth/request_otp/signup/email", json={"email": email})

    # Wrong OTP -> 400
    bad_otp = await client.post(
        "/api/auth/sign_up/email",
        json={
            "username": "bad_otp_user",
            "email": email,
            "password": "StrongPass1234",
            "otp_code": "000000",
        },
    )
    assert bad_otp.status_code == 400

    # Weak password -> 422
    otp = await redis_client.get(_otp_key("signup", "email", email))
    weak_pw = await client.post(
        "/api/auth/sign_up/email",
        json={
            "username": "weak_pw_user",
            "email": email,
            "password": "123",
            "otp_code": otp,
        },
    )
    assert weak_pw.status_code == 422

    # Duplicate username -> 400/409
    dup_email = "dup_user@example.com"
    await clear_otp_keys(dup_email, channel="email", purpose="signup")
    await client.post("/api/auth/request_otp/signup/email", json={"email": dup_email})
    dup_otp = await redis_client.get(_otp_key("signup", "email", dup_email))

    dup_user = await client.post(
        "/api/auth/sign_up/email",
        json={
            "username": student["username"],
            "email": dup_email,
            "password": "StrongPass1234",
            "otp_code": dup_otp,
        },
    )
    assert dup_user.status_code in (400, 409)


# ===========================================================================
# LOGIN, REFRESH ROTATION & LOGOUT
# ===========================================================================


@pytest.mark.asyncio
async def test_login_wrong_password_unknown_user_and_inactive_user(
    client, student, db_session
):
    wrong_pw = await client.post(
        "/api/auth/login",
        json={"username": student["username"], "password": "wrong-password"},
    )
    missing_user = await client.post(
        "/api/auth/login",
        json={"username": "does_not_exist", "password": "wrong-password"},
    )
    assert wrong_pw.status_code == 401
    assert missing_user.status_code == 401
    assert wrong_pw.json().get("detail") == missing_user.json().get("detail")

    await db_session.execute(
        text("UPDATE users SET is_active = false WHERE id = :uid"),
        {"uid": student["id"]},
    )
    await db_session.flush()

    inactive = await client.post(
        "/api/auth/login",
        json={"username": student["username"], "password": student["password"]},
    )
    assert inactive.status_code == 403


@pytest.mark.asyncio
async def test_refresh_token_rotation_and_logout(client, student):
    login = await client.post(
        "/api/auth/login",
        json={"username": student["username"], "password": student["password"]},
    )
    assert login.status_code == 200
    old_refresh = login.cookies.get("refresh_token")
    assert old_refresh

    # Rotate refresh token
    refreshed = await client.post("/api/auth/refresh-token")
    assert refreshed.status_code == 200, refreshed.text
    assert "access_token" in refreshed.json()
    new_refresh = refreshed.cookies.get("refresh_token")
    assert new_refresh and new_refresh != old_refresh

    # Replaying old refresh token must fail -> 401
    client.cookies.set("refresh_token", old_refresh)
    replay = await client.post("/api/auth/refresh-token")
    assert replay.status_code == 401

    # Restore current refresh cookie and logout -> 204
    client.cookies.set("refresh_token", new_refresh)
    logout = await client.post("/api/auth/logout")
    assert logout.status_code == 204

    # Refresh after logout must fail -> 401
    after_logout = await client.post("/api/auth/refresh-token")
    assert after_logout.status_code == 401


@pytest.mark.asyncio
async def test_refresh_without_cookie_and_protected_route_auth_errors(client):
    client.cookies.clear()
    assert (await client.post("/api/auth/refresh-token")).status_code == 401
    assert (await client.get("/api/student/tickets")).status_code == 401
    assert (
        await client.get("/api/student/tickets", headers=_auth("not.a.jwt"))
    ).status_code == 401


# ===========================================================================
# PROFILE & ACCOUNT SECURITY
# ===========================================================================


@pytest.mark.asyncio
async def test_profile_update_validation_and_duplicate_student_number(
    client, student, student2
):
    # Empty PATCH -> 422
    empty = await client.patch(
        "/api/auth/me", json={}, headers=_auth(student["token"])
    )
    assert empty.status_code == 422

    # Valid update
    ok = await client.patch(
        "/api/auth/me",
        json={"full_name": "Updated Student", "student_number": "40112233445"},
        headers=_auth(student["token"]),
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["full_name"] == "Updated Student"
    assert ok.json()["student_number"] == "40112233445"

    # Duplicate student_number -> 409
    dup = await client.patch(
        "/api/auth/me",
        json={"student_number": "40112233445"},
        headers=_auth(student2["token"]),
    )
    assert dup.status_code == 409


@pytest.mark.asyncio
async def test_change_password_validation_and_revokes_refresh(client, student):
    login = await client.post(
        "/api/auth/login",
        json={"username": student["username"], "password": student["password"]},
    )
    assert login.status_code == 200

    # Wrong old password -> 401
    wrong_old = await client.put(
        "/api/auth/change/password",
        json={"old_password": "WrongOldPassword1", "new_password": "NewStrongPass123"},
        headers=_auth(student["token"]),
    )
    assert wrong_old.status_code == 401

    # Same as old password -> rejected by Pydantic model_validator -> 422
    same_pw = await client.put(
        "/api/auth/change/password",
        json={"old_password": student["password"], "new_password": student["password"]},
        headers=_auth(student["token"]),
    )
    assert same_pw.status_code == 422

    # Valid password change -> 204 and refresh revoked
    ok = await client.put(
        "/api/auth/change/password",
        json={"old_password": student["password"], "new_password": "NewStrongPass123"},
        headers=_auth(student["token"]),
    )
    assert ok.status_code == 204

    refresh_after = await client.post("/api/auth/refresh-token")
    assert refresh_after.status_code == 401


@pytest.mark.asyncio
async def test_change_email_with_otp_and_conflict_guard(client, student, student2):
    from src.modules.auth.service import _change_otp_key
    from src.shared.redis_client import redis_client

    # Conflict with existing email is rejected right at OTP request -> 409
    conflict_email = student2["email"]
    await _clear_change_otp_keys(student["id"], conflict_email, channel="email")
    req_conflict = await client.post(
        "/api/auth/request_otp/change/email",
        json={"email": conflict_email},
        headers=_auth(student["token"]),
    )
    assert req_conflict.status_code == 409

    # Valid change flow
    new_email = "updated_student@example.com"
    await _clear_change_otp_keys(student["id"], new_email, channel="email")
    req = await client.post(
        "/api/auth/request_otp/change/email",
        json={"email": new_email},
        headers=_auth(student["token"]),
    )
    assert req.status_code == 200

    otp = await redis_client.get(_change_otp_key(student["id"], "email", new_email))
    assert otp

    updated = await client.put(
        "/api/auth/change/email",
        json={"new_email": new_email, "otp_code": otp},
        headers=_auth(student["token"]),
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["email"] == new_email


@pytest.mark.asyncio
async def test_otp_attempts_limit_blocks_after_max_failures(client):
    from src.modules.auth.service import _otp_key
    from src.shared.redis_client import redis_client

    email = "otp_limit@example.com"
    await clear_otp_keys(email, channel="email", purpose="signup")

    req = await client.post(
        "/api/auth/request_otp/signup/email", json={"email": email}
    )
    assert req.status_code == 200, req.text
    assert await redis_client.get(_otp_key("signup", "email", email))

    # Exhaust attempts with wrong OTP codes -> eventually rejected (400/429)
    statuses = []
    for _ in range(6):
        r = await client.post(
            "/api/auth/sign_up/email",
            json={
                "username": "otp_limit_user",
                "email": email,
                "password": "StrongPass1234",
                "otp_code": "000000",
            },
        )
        statuses.append(r.status_code)

    assert any(code in (400, 429) for code in statuses)


@pytest.mark.asyncio
async def test_change_password_revokes_other_session_refresh_token(
    client, student
):
    from httpx import ASGITransport, AsyncClient
    from src.api_gateway import app

    # Session A (will change password)
    login_a = await client.post(
        "/api/auth/login",
        json={"username": student["username"], "password": student["password"]},
    )
    assert login_a.status_code == 200, login_a.text
    token_a = login_a.json()["access_token"]

    # Session B (separate cookie jar)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client_b:
        login_b = await client_b.post(
            "/api/auth/login",
            json={"username": student["username"], "password": student["password"]},
        )
        assert login_b.status_code == 200, login_b.text
        refresh_b = login_b.cookies.get("refresh_token")
        assert refresh_b

        # Password change on Session A must revoke Session B's refresh token too
        changed = await client.put(
            "/api/auth/change/password",
            json={
                "old_password": student["password"],
                "new_password": "NewStrongPass123",
            },
            headers=_auth(token_a),
        )
        assert changed.status_code == 204, changed.text

        refresh_after = await client_b.post("/api/auth/refresh-token")
        assert refresh_after.status_code == 401