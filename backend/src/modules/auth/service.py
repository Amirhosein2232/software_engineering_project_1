import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.modules.auth import repository as repo
from src.modules.auth.models import User
from src.modules.auth.validation import UserOut
from src.shared import cache
from src.shared.config import settings
from src.shared.jwt_toolkit import create_access_token
from src.shared.redis_client import redis_client
from src.shared.security import hash_password, verify_password


# ---------------------------------------------------------------------------
# OTP helpers (internal)
# ---------------------------------------------------------------------------

OTP_TTL_SECONDS = 120
OTP_MAX_ATTEMPTS = 5
OTP_REQUEST_COOLDOWN_SECONDS = 30

_CONSUME_OTP_LUA = """
local val = redis.call('GET', KEYS[1])
if not val then
    return -1
end
if val == ARGV[1] then
    redis.call('DEL', KEYS[1])
    redis.call('DEL', KEYS[2])
    return 1
end
local attempts = redis.call('INCR', KEYS[2])
local ttl = redis.call('TTL', KEYS[1])
if ttl and ttl > 0 then
    redis.call('EXPIRE', KEYS[2], ttl)
end
if attempts >= tonumber(ARGV[2]) then
    redis.call('DEL', KEYS[1])
    redis.call('DEL', KEYS[2])
    return -2
end
return 0
"""


def _generate_otp() -> str:
    """6-digit zero-padded numeric code (000000-999999)."""
    return f"{secrets.randbelow(1_000_000):06d}"


def _otp_key(purpose: str, channel: str, identifier: str | int) -> str:
    return f"otp:{purpose}:{channel}:{identifier}"


def _normalize_contact(channel: str, contact: str) -> str:
    if channel == "email":
        return contact.strip().lower()
    return contact.strip()


def _change_otp_key(user_id: int, channel: str, contact: str) -> str:
    normalized = _normalize_contact(channel, contact)
    return _otp_key("change", channel, f"{user_id}:{normalized}")


async def _store_otp(key: str, code: str, ttl_seconds: int = OTP_TTL_SECONDS) -> None:
    await redis_client.set(key, code, ex=ttl_seconds)

async def _consume_otp(key: str, submitted: str) -> None:
    attempts_key = f"{key}:attempts"
    result = await redis_client.eval(
        _CONSUME_OTP_LUA,
        2,
        key,
        attempts_key,
        submitted,
        str(OTP_MAX_ATTEMPTS),
    )
    if result == 1:
        return
    if result == -1:
        raise HTTPException(400, "OTP expired or not requested")
    if result == -2:
        raise HTTPException(429, "Too many invalid OTP attempts; request a new code")
    raise HTTPException(400, "Invalid OTP")


# ---------------------------------------------------------------------------
# Token helpers (internal)
# ---------------------------------------------------------------------------

def _hash_refresh_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


async def _issue_tokens(
    db: AsyncSession,
    user: User,
    role_name: str,
    *,
    session_id: str,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> tuple[str, str]:
    """Return (access_token, raw_refresh_token). Stores refresh hash in DB."""
    access = create_access_token(user.id, role_name, session_id)

    raw_refresh = secrets.token_urlsafe(48)
    expires_at = datetime.now(timezone.utc) + timedelta(
        days=settings.refresh_token_expire_days
    )
    await repo.create_refresh_token(
        db,
        user_id=user.id,
        session_id=session_id,
        token_hash=_hash_refresh_token(raw_refresh),
        expires_at=expires_at,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    return access, raw_refresh


async def _get_student_role_id(db: AsyncSession) -> int:
    role = await repo.get_role_by_name(db, "student")
    if role is None:
        raise HTTPException(500, "Server misconfigured: 'student' role missing")
    return role.id


async def _get_role_name(db: AsyncSession, role_id: int) -> str:
    role = await repo.get_role_by_id(db, role_id)
    if role is None:
        raise HTTPException(500, "Server misconfigured: role missing")
    return role.name


# ---------------------------------------------------------------------------
# OTP request
# ---------------------------------------------------------------------------

async def request_otp_service(
    db: AsyncSession,
    *,
    purpose: str,
    channel: str,
    contact: str,
    user_id: int | None = None,
) -> None:
    if channel not in ("email", "phone"):
        raise HTTPException(400, "Invalid channel")
    if purpose not in ("signup", "change"):
        raise HTTPException(400, "Invalid purpose")
    if purpose == "change" and user_id is None:
        raise HTTPException(400, "user_id is required for purpose='change'")

    normalized = _normalize_contact(channel, contact)

    # 1. Cooldown to prevent spam
    cooldown_key = f"otp:cooldown:{purpose}:{channel}:{normalized}"
    if await redis_client.exists(cooldown_key):
        raise HTTPException(
            429, f"Please wait before requesting another OTP (cooldown {OTP_REQUEST_COOLDOWN_SECONDS}s)"
        )

    # 2. Duplicate / conflict checks
    if purpose == "signup":
        if channel == "email":
            if await repo.get_user_by_email(db, normalized):
                raise HTTPException(409, "Email already registered")
        else:
            if await repo.get_user_by_phone(db, normalized):
                raise HTTPException(409, "Phone already registered")
        key = _otp_key("signup", channel, normalized)
    else:  # change
        if channel == "email":
            existing = await repo.get_user_by_email(db, normalized)
        else:
            existing = await repo.get_user_by_phone(db, normalized)
        if existing is not None and existing.id != user_id:
            raise HTTPException(409, "This contact is already registered to another account")
        key = _change_otp_key(user_id, channel, normalized)

    # 3. Generate + store
    code = _generate_otp()
    await _store_otp(key, code)
    await redis_client.set(cooldown_key, "1", ex=OTP_REQUEST_COOLDOWN_SECONDS)

    # TODO: replace print with real SMS/email provider
    print(f"[OTP] purpose={purpose} channel={channel} to={normalized} code={code}")


# ---------------------------------------------------------------------------
# Signup
# ---------------------------------------------------------------------------

async def signup_by_email_service(
    db: AsyncSession,
    *,
    username: str,
    password: str,
    email: str,
    otp_code: str,
    full_name: str | None = None,
    student_number: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> tuple[str, str]:
    normalized_email = _normalize_contact("email", email)
    await _consume_otp(_otp_key("signup", "email", normalized_email), otp_code)

    if await repo.get_user_by_username(db, username):
        raise HTTPException(409, "Username already taken")
    if await repo.get_user_by_email(db, normalized_email):
        raise HTTPException(409, "Email already registered")
    if student_number and await repo.get_user_by_student_number(db, student_number):
        raise HTTPException(409, "Student number already registered")

    role_id = await _get_student_role_id(db)
    session_id = str(uuid4())

    try:
        user = await repo.create_user(
            db,
            username=username,
            password_hash=hash_password(password),
            role_id=role_id,
            email=normalized_email,
            full_name=full_name,
            student_number=student_number,
        )
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "Conflict: duplicate user data")

    tokens = await _issue_tokens(
        db,
        user,
        "student",
        session_id=session_id,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    await db.commit()
    return tokens


async def signup_by_phone_service(
    db: AsyncSession,
    *,
    username: str,
    password: str,
    phone_number: str,
    otp_code: str,
    full_name: str | None = None,
    student_number: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> tuple[str, str]:
    normalized_phone = _normalize_contact("phone", phone_number)
    await _consume_otp(_otp_key("signup", "phone", normalized_phone), otp_code)

    if await repo.get_user_by_username(db, username):
        raise HTTPException(409, "Username already taken")
    if await repo.get_user_by_phone(db, normalized_phone):
        raise HTTPException(409, "Phone already registered")
    if student_number and await repo.get_user_by_student_number(db, student_number):
        raise HTTPException(409, "Student number already registered")

    role_id = await _get_student_role_id(db)
    session_id = str(uuid4())

    try:
        user = await repo.create_user(
            db,
            username=username,
            password_hash=hash_password(password),
            role_id=role_id,
            phone_number=normalized_phone,
            full_name=full_name,
            student_number=student_number,
        )
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "Conflict: duplicate user data")

    tokens = await _issue_tokens(
        db,
        user,
        "student",
        session_id=session_id,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    await db.commit()
    return tokens


# ---------------------------------------------------------------------------
# Session lifecycle
# ---------------------------------------------------------------------------

async def login_service(
    db: AsyncSession,
    *,
    username: str,
    password: str,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> tuple[str, str]:
    user = await repo.get_user_by_username(db, username)
    if user is None or not verify_password(password, user.password_hash):
        raise HTTPException(401, "Invalid credentials")

    if not user.is_active:
        raise HTTPException(403, "Account disabled")

    role_name = await _get_role_name(db, user.role_id)
    session_id = str(uuid4())

    tokens = await _issue_tokens(
        db,
        user,
        role_name,
        session_id=session_id,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    await db.commit()
    return tokens


async def refresh_service(
    db: AsyncSession,
    *,
    refresh_token: str,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> tuple[str, str]:
    token_hash = _hash_refresh_token(refresh_token)
    stored = await repo.get_refresh_token_for_update(db, token_hash)

    if stored is None or stored.is_revoked:
        await db.rollback()
        raise HTTPException(401, "Invalid refresh token")
    if stored.expires_at <= datetime.now(timezone.utc):
        await db.rollback()
        raise HTTPException(401, "Refresh token expired")

    user = await repo.get_user_by_id(db, stored.user_id)
    if user is None or not user.is_active:
        await db.rollback()
        raise HTTPException(401, "User unavailable")

    stored.is_revoked = True
    await db.flush()

    role_name = await _get_role_name(db, user.role_id)
    tokens = await _issue_tokens(
        db,
        user,
        role_name,
        session_id=stored.session_id,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    await db.commit()
    return tokens


async def logout_service(
    db: AsyncSession,
    *,
    refresh_token: str,
) -> None:
    token_hash = _hash_refresh_token(refresh_token)
    stored = await repo.get_refresh_token_by_hash(db, token_hash)
    if stored is not None and not stored.is_revoked:
        await repo.revoke_session_refresh_tokens(db, stored.session_id)
        await db.commit()


# ---------------------------------------------------------------------------
# Profile
# ---------------------------------------------------------------------------

async def get_me_service(db: AsyncSession, user: User) -> UserOut:
    role = await repo.get_role_by_id(db, user.role_id)
    if role is None:
        raise HTTPException(500, "Server misconfigured: role missing")
    return UserOut(
        id=user.id,
        username=user.username,
        email=user.email,
        phone_number=user.phone_number,
        full_name=user.full_name,
        student_number=user.student_number,
        role_name=role.name,
        is_active=user.is_active,
        created_at=user.created_at,
    )


async def update_profile_service(
    db: AsyncSession,
    user: User,
    *,
    full_name: str | None = None,
    student_number: str | None = None,
) -> UserOut:
    # `user` may have come from the cache as a detached instance — re-load
    # it into this session so flush()/refresh() work on it.
    user = await db.get(User, user.id) or user

    if student_number is not None and student_number != user.student_number:
        existing = await repo.get_user_by_student_number(db, student_number)
        if existing is not None and existing.id != user.id:
            raise HTTPException(409, "Student number already registered")
    try:
        updated = await repo.update_user_profile(
            db, user, full_name=full_name, student_number=student_number
        )
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "Student number already registered")

    await db.commit()

    await cache.delete(cache.user_key(updated.id))

    role = await repo.get_role_by_id(db, updated.role_id)
    if role is None:
        raise HTTPException(500, "Server misconfigured: role missing")

    return UserOut(
        id=updated.id, username=updated.username, email=updated.email,
        phone_number=updated.phone_number, full_name=updated.full_name,
        student_number=updated.student_number,
        role_name=role.name,
        is_active=updated.is_active, created_at=updated.created_at,
    )


# ---------------------------------------------------------------------------
# Account security
# ---------------------------------------------------------------------------

async def change_password_service(
    db: AsyncSession,
    user: User,
    *,
    old_password: str,
    new_password: str,
) -> None:
    # `user` may have come from the cache as a detached instance — re-load
    # it into this session so flush()/refresh() work on it.
    user = await db.get(User, user.id) or user

    if not verify_password(old_password, user.password_hash):
        raise HTTPException(401, "Old password is incorrect")

    if old_password == new_password:
        raise HTTPException(400, "New password must differ from old password")

    await repo.update_user_password(db, user, hash_password(new_password))
    await repo.revoke_all_user_refresh_tokens(db, user.id)
    await db.commit()

    await cache.delete(cache.user_key(user.id))


async def change_email_service(
    db: AsyncSession,
    user: User,
    *,
    new_email: str,
    otp_code: str,
) -> User:
    # `user` may have come from the cache as a detached instance — re-load
    # it into this session so flush()/refresh() work on it.
    user = await db.get(User, user.id) or user

    normalized = _normalize_contact("email", new_email)
    await _consume_otp(_change_otp_key(user.id, "email", normalized), otp_code)

    if normalized == user.email:
        return user

    if await repo.get_user_by_email(db, normalized):
        raise HTTPException(409, "Email already registered")

    try:
        updated = await repo.update_user_email(db, user, normalized)
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "Email already registered")

    await db.commit()

    await cache.delete(cache.user_key(updated.id))

    return updated


async def change_phone_service(
    db: AsyncSession,
    user: User,
    *,
    new_phone: str,
    otp_code: str,
) -> User:
    # `user` may have come from the cache as a detached instance — re-load
    # it into this session so flush()/refresh() work on it.
    user = await db.get(User, user.id) or user

    normalized = _normalize_contact("phone", new_phone)
    await _consume_otp(_change_otp_key(user.id, "phone", normalized), otp_code)

    if normalized == user.phone_number:
        return user

    if await repo.get_user_by_phone(db, normalized):
        raise HTTPException(409, "Phone already registered")

    try:
        updated = await repo.update_user_phone(db, user, normalized)
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "Phone already registered")

    await db.commit()

    await cache.delete(cache.user_key(updated.id))

    return updated