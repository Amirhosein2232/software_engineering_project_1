import os
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

# --- CONFIG: Verify these 3 imports match your exact object names ---
from src.api_gateway import app
from src.shared.database import get_db
from src.shared.base import Base

# Import all models so Base.metadata knows about every table before create_all()
from src.modules.auth import models as auth_models  # noqa: F401
from src.modules.student import models as student_models  # noqa: F401
from src.modules.operator import models as operator_models  # noqa: F401
from src.modules.admin import models as admin_models  # noqa: F401

TEST_DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://postgres:test_password@localhost:5433/university_tickets_test",
)


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


@pytest_asyncio.fixture(scope="session")
async def engine():
    eng = create_async_engine(TEST_DATABASE_URL, future=True)
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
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


async def _create_and_login_user(
    client: AsyncClient,
    db_session: AsyncSession,
    username: str,
    email: str,
    password: str = "StrongPass1234",
    role: str | None = None,
) -> dict:
    # 1. Register user via API
    await client.post(
        "/auth/register",
        json={
            "username": username,
            "email": email,
            "password": password,
            "full_name": username.replace("_", " ").title(),
        },
    )

    # 2. Promote role directly in DB if needed (adjust table/column names if your schema differs)
    if role:
        await db_session.execute(
            text(
                """
                UPDATE users
                SET role_id = (SELECT id FROM roles WHERE LOWER(name) = :role LIMIT 1)
                WHERE username = :username
                """
            ),
            {"role": role.lower(), "username": username},
        )
        await db_session.flush()

    # 3. Login to get JWT with the updated role
    login_res = await client.post(
        "/auth/login",
        data={"username": username, "password": password},
    )
    token = login_res.json().get("access_token", "")

    # Fetch user ID for tests like test_operator_cannot_change_roles
    user_row = await db_session.execute(
        text("SELECT id FROM users WHERE username = :username"),
        {"username": username},
    )
    user_id = user_row.scalar_one_or_none()

    return {
        "id": user_id,
        "username": username,
        "email": email,
        "password": password,
        "token": token,
    }


@pytest_asyncio.fixture
async def student(client, db_session):
    return await _create_and_login_user(
        client, db_session, "student_one", "student1@test.local"
    )


@pytest_asyncio.fixture
async def student2(client, db_session):
    return await _create_and_login_user(
        client, db_session, "student_two", "student2@test.local"
    )


@pytest_asyncio.fixture
async def operator(client, db_session):
    return await _create_and_login_user(
        client, db_session, "operator_one", "operator1@test.local", role="operator"
    )


@pytest_asyncio.fixture
async def admin(client, db_session):
    return await _create_and_login_user(
        client, db_session, "admin_one", "admin1@test.local", role="admin"
    )


@pytest_asyncio.fixture
async def ticket(client, student):
    res = await client.post(
        "/student/tickets",
        json={"title": "Test Ticket", "description": "Sample issue description"},
        headers=_auth(student["token"]),
    )
    return res.json()
