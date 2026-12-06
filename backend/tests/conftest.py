import os
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.api_gateway import app
from src.shared.database import get_db
from src.shared.base import Base

# Register all models so Base.metadata is complete before create_all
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


@pytest_asyncio.fixture(scope="session")
async def engine():
    eng = create_async_engine(TEST_DATABASE_URL, future=True)
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    # Seed roles once — the app assumes 'student'/'operator'/'admin' exist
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
    """
    Register via /auth/sign_up/email, optionally promote role via DB,
    then log in. Uses OTP directly from the service layer to bypass
    Redis in tests.
    """
    # 1. Request OTP (the service stores it in Redis keyed by email)
    from src.modules.auth.service import _otp_key
    from src.shared.redis_client import redis_client

    await client.post(
        "/auth/request_otp/signup/email",
        json={"email": email},
    )
    otp = await redis_client.get(_otp_key("signup", "email", email))

    # 2. Complete signup
    r = await client.post(
        "/auth/sign_up/email",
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

    # 3. Promote role if needed (DB-level, then re-login for new JWT)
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
            "/auth/login",
            json={"username": username, "password": password},
        )
        assert r.status_code == 200, f"login after role change failed: {r.text}"
        access_token = r.json()["access_token"]

    # 4. Fetch user id for tests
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


# ---------------------------------------------------------------- fixtures

@pytest_asyncio.fixture
async def student(client, db_session):
    return await _register_and_login(
        client, db_session, "student_one", "student1@test.local"
    )


@pytest_asyncio.fixture
async def student2(client, db_session):
    return await _register_and_login(
        client, db_session, "student_two", "student2@test.local"
    )


@pytest_asyncio.fixture
async def operator(client, db_session):
    return await _register_and_login(
        client, db_session, "operator_one", "operator1@test.local", role_name="operator"
    )


@pytest_asyncio.fixture
async def admin(client, db_session):
    return await _register_and_login(
        client, db_session, "admin_one", "admin1@test.local", role_name="admin"
    )


@pytest_asyncio.fixture
async def category(db_session):
    """A category the student can attach tickets to."""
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
    """
    A ticket that's been created by a student AND routed to a department
    the operator belongs to. Needed for operator tests.
    """
    # 1. Student creates the ticket
    res = await client.post(
        "/student/tickets",
        json={
            "title": "Test Ticket",
            "description": "Sample issue description that is long enough.",
            "category_id": category["id"],
        },
        headers=_auth(student["token"]),
    )
    assert res.status_code in (200, 201), res.text
    ticket = res.json()

    # 2. Add operator to the department (via DB, admin endpoint is the prod path)
    from src.modules.admin.models import DepartmentMember
    db_session.add(DepartmentMember(department_id=department["id"], user_id=operator["id"]))
    await db_session.flush()

    # 3. Route ticket to the department (via DB; admin endpoint could also be used)
    from src.modules.operator.models import TicketAssignment
    db_session.add(TicketAssignment(
        ticket_id=ticket["id"],
        department_id=department["id"],
        assigned_to=None,
        assigned_by=None,
    ))
    await db_session.flush()

    return ticket