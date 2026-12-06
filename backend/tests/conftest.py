import os
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.api_gateway import app
from src.shared.database import get_db
from src.shared.base import Base

from src.modules.auth import models as auth_models            # noqa: F401
from src.modules.student import models as student_models      # noqa: F401
from src.modules.operator import models as operator_models    # noqa: F401
from src.modules.admin import models as admin_models          # noqa: F401

TEST_DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://postgres:postgres@localhost:5433/university_tickets_test",
)


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


@pytest_asyncio.fixture
async def engine():
    eng = create_async_engine(TEST_DATABASE_URL, future=True)
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    async with eng.begin() as conn:
        await conn.execute(text("""
            INSERT INTO roles (name, description) VALUES
                ('student',  'Student user'),
                ('operator', 'Department operator'),
                ('admin',    'System administrator')
            ON CONFLICT (name) DO NOTHING
        """))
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

    # Clear any leftover OTP/cooldown for this email from a previous test
    await redis_client.delete(
        _otp_key("signup", "email", email),
        f"otp:cooldown:signup:email:{email}",
    )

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
    from src.modules.admin.models import Category
    cat = Category(name="General", description="General issues")
    db_session.add(cat)
    await db_session.flush()
    return {"id": cat.id, "name": cat.name}


@pytest_asyncio.fixture
async def department(db_session):
    from src.modules.admin.models import Department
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

    from src.modules.admin.models import DepartmentMember
    db_session.add(DepartmentMember(department_id=department["id"], user_id=operator["id"]))
    await db_session.flush()

    from src.modules.operator.models import TicketAssignment
    db_session.add(TicketAssignment(
        ticket_id=ticket["id"],
        department_id=department["id"],
        assigned_to=None,
        assigned_by=None,
    ))
    await db_session.flush()

    return ticket