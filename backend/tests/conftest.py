"""Test fixtures.

Tests run against a real Postgres database (`<db>_test`), because tenant isolation and pgvector
behaviour are exactly what we need to verify, and SQLite would not exercise them. Tables are created
once per session and truncated between tests. The AI provider is forced to the mock.
"""
import os

os.environ["LLM_PROVIDER"] = "mock"
os.environ["WORKFLOW_WORKER_ENABLED"] = "false"  # tests run workflows synchronously (drain)
import tempfile  # noqa: E402

os.environ["UPLOAD_DIR"] = tempfile.mkdtemp(prefix="procura-test-uploads-")
_base_url = os.environ.get(
    "DATABASE_URL", "postgresql+psycopg://procura:procura@localhost:5433/procura"
)
if not _base_url.rsplit("/", 1)[1].endswith("_test"):
    _base_url = _base_url + "_test"
os.environ["DATABASE_URL"] = _base_url

from collections.abc import Callable, Iterator  # noqa: E402

import bcrypt  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

import app.models  # noqa: E402,F401
from app.core.permissions import Role  # noqa: E402
from app.db.session import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Organization, User  # noqa: E402

TEST_PASSWORD = "Password123!"
# Hash once with the minimum bcrypt cost: verification speed is set by the hash, and
# production cost (12) would add ~0.25s to every test login.
_PW_HASH = bcrypt.hashpw(TEST_PASSWORD.encode(), bcrypt.gensalt(rounds=4)).decode()


def _ensure_database() -> None:
    server_url, db_name = _base_url.rsplit("/", 1)
    admin = create_engine(f"{server_url}/postgres", isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        exists = conn.scalar(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": db_name})
        if not exists:
            conn.execute(text(f'CREATE DATABASE "{db_name}"'))
    admin.dispose()


@pytest.fixture(scope="session", autouse=True)
def _schema() -> Iterator[None]:
    _ensure_database()
    with engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield


@pytest.fixture(autouse=True)
def _clean_tables() -> Iterator[None]:
    yield
    tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


@pytest.fixture(autouse=True)
def _reset_ai_client() -> Iterator[None]:
    """Each test gets a fresh AI client (tests may swap in one with scripted failures)."""
    from app.ai.client import set_ai_client

    set_ai_client(None)
    yield
    set_ai_client(None)


@pytest.fixture
def db() -> Iterator[Session]:
    session = SessionLocal()
    yield session
    session.close()


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture
def make_org(db: Session) -> Callable[..., Organization]:
    def _make(slug: str = "acme", name: str | None = None) -> Organization:
        org = Organization(name=name or slug.title(), slug=slug)
        db.add(org)
        db.commit()
        return org

    return _make


@pytest.fixture
def make_user(db: Session) -> Callable[..., User]:
    def _make(role: Role, org: Organization | None, email: str | None = None) -> User:
        user = User(
            org_id=org.id if org else None,
            email=email or f"{role.value}@{org.slug if org else 'platform'}.example.com",
            full_name=f"Test {role.value}",
            password_hash=_PW_HASH,
            role=role,
        )
        db.add(user)
        db.commit()
        return user

    return _make


@pytest.fixture
def auth(client: TestClient) -> Callable[[User], dict[str, str]]:
    """Log in through the real endpoint and return Authorization headers."""

    def _auth(user: User) -> dict[str, str]:
        res = client.post("/auth/login", json={"email": user.email, "password": TEST_PASSWORD})
        assert res.status_code == 200, res.text
        return {"Authorization": f"Bearer {res.json()['access_token']}"}

    return _auth
