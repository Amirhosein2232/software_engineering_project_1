from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.modules.auth.models import RefreshToken, Role, User
from src.shared import cache


USER_TTL_SECONDS = 60


def _user_to_dict(u: User) -> dict:
    return {
        "id": u.id,
        "username": u.username,
        "email": u.email,
        "phone_number": u.phone_number,
        "password_hash": u.password_hash,
        "full_name": u.full_name,
        "student_number": u.student_number,
        "role_id": u.role_id,
        "is_active": u.is_active,
        "created_at": u.created_at.isoformat(),
    }


def _user_from_dict(d: dict) -> User:
    return User(
        id=d["id"],
        username=d["username"],
        email=d.get("email"),
        phone_number=d.get("phone_number"),
        password_hash=d["password_hash"],
        full_name=d.get("full_name"),
        student_number=d.get("student_number"),
        role_id=d["role_id"],
        is_active=d["is_active"],
        created_at=datetime.fromisoformat(d["created_at"]),
    )


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------

async def get_user_by_id(db: AsyncSession, user_id: int) -> User | None:
    cached = await cache.get_json(cache.user_key(user_id))
    if cached is not None:
        return _user_from_dict(cached)

    user = await db.get(User, user_id)
    if user is not None:
        await cache.set_json(cache.user_key(user_id), _user_to_dict(user), USER_TTL_SECONDS)
    return user


async def get_user_by_username(db: AsyncSession, username: str) -> User | None:
    result = await db.execute(select(User).where(User.username == username))
    return result.scalar_one_or_none()


async def get_user_by_email(db: AsyncSession, email: str) -> User | None:
    result = await db.execute(select(User).where(User.email == email))
    return result.scalar_one_or_none()


async def get_user_by_phone(db: AsyncSession, phone_number: str) -> User | None:
    result = await db.execute(select(User).where(User.phone_number == phone_number))
    return result.scalar_one_or_none()


async def get_user_by_student_number(
    db: AsyncSession, student_number: str
) -> User | None:
    result = await db.execute(
        select(User).where(User.student_number == student_number)
    )
    return result.scalar_one_or_none()


async def create_user(
    db: AsyncSession,
    *,
    username: str,
    password_hash: str,
    role_id: int,
    email: str | None = None,
    phone_number: str | None = None,
    full_name: str | None = None,
    student_number: str | None = None,
) -> User:
    user = User(
        username=username,
        password_hash=password_hash,
        role_id=role_id,
        email=email,
        phone_number=phone_number,
        full_name=full_name,
        student_number=student_number,
    )
    db.add(user)
    await db.flush()
    await db.refresh(user)
    return user


async def update_user_profile(
    db: AsyncSession,
    user: User,
    *,
    full_name: str | None = None,
    student_number: str | None = None,
) -> User:
    if full_name is not None:
        user.full_name = full_name
    if student_number is not None:
        user.student_number = student_number
    await db.flush()
    await db.refresh(user)
    return user


async def update_user_password(db: AsyncSession, user: User, password_hash: str) -> User:
    user.password_hash = password_hash
    await db.flush()
    return user


async def update_user_email(db: AsyncSession, user: User, new_email: str) -> User:
    user.email = new_email
    await db.flush()
    await db.refresh(user)
    return user


async def update_user_phone(db: AsyncSession, user: User, new_phone: str) -> User:
    user.phone_number = new_phone
    await db.flush()
    await db.refresh(user)
    return user


async def set_user_active(db: AsyncSession, user: User, is_active: bool) -> User:
    user.is_active = is_active
    await db.flush()
    await db.refresh(user)
    return user


# ---------------------------------------------------------------------------
# Roles
# ---------------------------------------------------------------------------

async def get_role_by_name(db: AsyncSession, name: str) -> Role | None:
    result = await db.execute(select(Role).where(Role.name == name))
    return result.scalar_one_or_none()


async def get_role_by_id(db: AsyncSession, role_id: int) -> Role | None:
    return await db.get(Role, role_id)


# ---------------------------------------------------------------------------
# Refresh tokens
# ---------------------------------------------------------------------------

async def create_refresh_token(
    db: AsyncSession,
    *,
    user_id: int,
    session_id: str,
    token_hash: str,
    expires_at: datetime,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> RefreshToken:
    token = RefreshToken(
        user_id=user_id,
        session_id=session_id,
        token_hash=token_hash,
        expires_at=expires_at,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    db.add(token)
    await db.flush()
    await db.refresh(token)
    return token


async def get_refresh_token_for_update(
    db: AsyncSession, token_hash: str
) -> RefreshToken | None:
    result = await db.execute(
        select(RefreshToken)
        .where(RefreshToken.token_hash == token_hash)
        .with_for_update()
    )
    return result.scalar_one_or_none()


async def get_refresh_token_by_hash(
    db: AsyncSession, token_hash: str
) -> RefreshToken | None:
    result = await db.execute(
        select(RefreshToken).where(RefreshToken.token_hash == token_hash)
    )
    return result.scalar_one_or_none()


async def revoke_all_user_refresh_tokens(db: AsyncSession, user_id: int) -> None:
    await db.execute(
        update(RefreshToken)
        .where(
            RefreshToken.user_id == user_id,
            RefreshToken.is_revoked.is_(False),
        )
        .values(is_revoked=True)
    )
    await db.flush()


async def revoke_session_refresh_tokens(db: AsyncSession, session_id: str) -> None:
    await db.execute(
        update(RefreshToken)
        .where(
            RefreshToken.session_id == session_id,
            RefreshToken.is_revoked.is_(False),
        )
        .values(is_revoked=True)
    )
    await db.flush()


async def has_active_session(db: AsyncSession, session_id: str) -> bool:
    result = await db.execute(
        select(RefreshToken.id)
        .where(
            RefreshToken.session_id == session_id,
            RefreshToken.is_revoked.is_(False),
            RefreshToken.expires_at > datetime.now(timezone.utc),
        )
        .limit(1)
    )
    return result.scalar_one_or_none() is not None