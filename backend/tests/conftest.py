import os
import re
import uuid
from pathlib import Path
from urllib.parse import urlparse, urlunparse

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.api_gateway import app
from src.shared.base import Base
from src.shared.database import get_db

# Import all models so Base.metadata has every table (modular monolith layout)
from src.modules.auth import models as auth_models          # noqa: F401
from src.modules.catalog import models as catalog_models    # noqa: F401
from src.modules.tickets import models as tickets_models    # noqa: F401


def _load_dotenv_if_present() -> None:
    """Load simple KEY=VALUE entries from backend/.env or .env if not already in env."""
    candidates = [
        Path(__file__).resolve().parents[1] / ".env",
        Path(__file__).resolve().parents[2] / ".env",
    ]
    env_file = next((p for p in candidates if p.exists()), None)
    if not env_file:
        return

    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


_load_dotenv_if_present()


@pytest_asyncio.fixture(autouse=True)
async def _flush_redis_between_tests():
    """Clear Redis cache + OTP state before and after every test.

    Prevents cached user/category/department entries (and OTP codes) from
    leaking across tests. Autouse so no test needs to opt in.
    """
    from src.shared.redis_client import redis_client

    await redis_client.flushdb()
    yield
    await redis_client.flushdb()


def _build_base_test_url() -> str:
    if os.getenv("TEST_DATABASE_URL"):
        return os.environ["TEST_DATABASE_URL"]
    user = os.getenv("DB_USER", "postgres")
    password = os.getenv("DB_PASSWORD", "postgres")
    host = os.getenv("DB_HOST", "localhost")
    port = os.getenv("DB_PORT", "5433")
    base_db = os.getenv("DB_NAME", "university_tickets")
    return f"postgresql+asyncpg://{user}:{password}@{host}:{port}/{base_db}_test"


def _replace_db_name(async_url: str, db_name: str) -> str:
    parsed = urlparse(async_url)
    return urlunparse(parsed._replace(path=f"/{db_name}"))


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


@pytest_asyncio.fixture(scope="session")
async def test_database_url():
    """
    Create an isolated temporary Postgres database for the test session and drop it
    afterward. Set EPHEMERAL_TEST_DB=0 in CI if you want to reuse a pre-created DB.
    """
    base_url = _build_base_test_url()
    if os.getenv("EPHEMERAL_TEST_DB", "1") != "1":
        yield base_url
        return

    db_name = f"pytest_tmp_{uuid.uuid4().hex[:12]}"
    assert re.fullmatch(r"[a-z0-9_]+", db_name)

    admin_url = _replace_db_name(base_url, "postgres")
    admin_engine = create_async_engine(admin_url, isolation_level="AUTOCOMMIT")
    async with admin_engine.connect() as conn:
        await conn.execute(text(f'CREATE DATABASE "{db_name}"'))
    await admin_engine.dispose()

    ephemeral_url = _replace_db_name(base_url, db_name)
    os.environ["TEST_DATABASE_URL"] = ephemeral_url

    try:
        yield ephemeral_url
    finally:
        cleanup_engine = create_async_engine(admin_url, isolation_level="AUTOCOMMIT")
        async with cleanup_engine.connect() as conn:
            await conn.execute(
                text(
                    """
                    SELECT pg_terminate_backend(pid)
                    FROM pg_stat_activity
                    WHERE datname = :dbname AND pid <> pg_backend_pid()
                    """
                ),
                {"dbname": db_name},
            )
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{db_name}"'))
        await cleanup_engine.dispose()


@pytest_asyncio.fixture
async def engine(test_database_url):
    eng = create_async_engine(test_database_url, future=True)
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    async with eng.begin() as conn:
        await conn.execute(
            text("""
                INSERT INTO roles (name, description) VALUES
                    ('student',  'Student user'),
                    ('operator', 'Department operator'),
                    ('admin',    'System administrator')
                ON CONFLICT (name) DO NOTHING
            """)
        )
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def db_session(engine):
    async with engine.connect() as conn:
        trans = await conn.begin()
        session_maker = async_sessionmaker(
            bind=conn, class_=AsyncSession, expire_on_commit=False
        )
        async with session_maker() as session:
            yield session
        await trans.rollback()


@pytest_asyncio.fixture
async def client(db_session):
    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


async def clear_otp_keys(contact: str, channel: str = "email", purpose: str = "signup") -> None:
    from src.modules.auth.service import _otp_key
    from src.shared.redis_client import redis_client

    await redis_client.delete(
        _otp_key(purpose, channel, contact),
        f"otp:cooldown:{purpose}:{channel}:{contact}",
    )


async def _register_and_login(
    client: AsyncClient,
    db_session: AsyncSession,
    username: str,
    email: str,
    password: str = "StrongPass1234",
    role_name: str | None = None,
) -> dict:
    from src.modules.auth.service import _otp_key
    from src.shared.redis_client import redis_client

    await clear_otp_keys(email, channel="email", purpose="signup")

    resp = await client.post(
        "/api/auth/request_otp/signup/email",
        json={"email": email},
    )
    assert resp.status_code == 200, f"OTP request failed: {resp.status_code} {resp.text}"

    otp = await redis_client.get(_otp_key("signup", "email", email))
    assert otp, "OTP was not stored in Redis"

    r = await client.post(
        "/api/auth/sign_up/email",
        json={
            "username": username,
            "email": email,
            "password": password,
            "otp_code": otp,
            "full_name": username.replace("_", " ").title(),
        },
    )
    assert r.status_code in (200, 201), f"signup failed: {r.status_code} {r.text}"
    access_token = r.json()["access_token"]

    if role_name:
        await db_session.execute(
            text("""
                UPDATE users
                SET role_id = (SELECT id FROM roles WHERE name = :role LIMIT 1)
                WHERE username = :username
            """),
            {"role": role_name, "username": username},
        )
        await db_session.flush()

        r = await client.post(
            "/api/auth/login",
            json={"username": username, "password": password},
        )
        assert r.status_code == 200, f"login after role change failed: {r.text}"
        access_token = r.json()["access_token"]

    row = await db_session.execute(
        text("SELECT id FROM users WHERE username = :username"),
        {"username": username},
    )
    user_id = row.scalar_one()

    return {
        "id": user_id,
        "username": username,
        "email": email,
        "password": password,
        "token": access_token,
    }


@pytest_asyncio.fixture
async def student(client, db_session):
    return await _register_and_login(
        client, db_session, "student_one", "student1@example.com"
    )


@pytest_asyncio.fixture
async def student2(client, db_session):
    return await _register_and_login(
        client, db_session, "student_two", "student2@example.com"
    )


@pytest_asyncio.fixture
async def operator(client, db_session):
    return await _register_and_login(
        client, db_session, "operator_one", "operator1@example.com", role_name="operator"
    )


@pytest_asyncio.fixture
async def admin(client, db_session):
    return await _register_and_login(
        client, db_session, "admin_one", "admin1@example.com", role_name="admin"
    )


@pytest_asyncio.fixture
async def category(db_session):
    from src.modules.catalog.models import Category

    cat = Category(name="General", description="General issues")
    db_session.add(cat)
    await db_session.flush()
    return {"id": cat.id, "name": cat.name}


@pytest_asyncio.fixture
async def department(db_session):
    from src.modules.catalog.models import Department

    dept = Department(name="IT Support", description="IT")
    db_session.add(dept)
    await db_session.flush()
    return {"id": dept.id, "name": dept.name}


@pytest_asyncio.fixture
async def routed_ticket(client, student, category, db_session, department, operator):
    res = await client.post(
        "/api/student/tickets",
        json={
            "title": "Test Ticket",
            "description": "Sample issue description that is long enough.",
            "category_id": category["id"],
        },
        headers=_auth(student["token"]),
    )
    assert res.status_code in (200, 201), res.text
    ticket = res.json()

    from src.modules.catalog.models import DepartmentMember
    from src.modules.tickets.models import TicketAssignment

    db_session.add(
        DepartmentMember(department_id=department["id"], user_id=operator["id"])
    )
    await db_session.flush()

    db_session.add(
        TicketAssignment(
            ticket_id=ticket["id"],
            department_id=department["id"],
            assigned_to=None,
            assigned_by=None,
        )
    )
    await db_session.flush()

    return ticket