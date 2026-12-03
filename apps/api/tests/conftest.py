import os
import uuid

os.environ.setdefault("APP_ENV", "test")
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://caw:caw@localhost:5432/caw_test")
os.environ["SEND_WINDOW"] = ""
os.environ["DEV_FAULT_UNCERTAIN_RECIPIENTS"] = ""

import psycopg  # noqa: E402
import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app import bootstrap, dispatch  # noqa: E402
from app.auth import Principal  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db import SessionLocal, engine, reset_engine  # noqa: E402

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PASSWORD = "test-password-123456"


def _admin_url() -> str:
    url = os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")
    return url.rsplit("/", 1)[0] + "/postgres"


@pytest.fixture(scope="session", autouse=True)
def database():
    get_settings.cache_clear()
    name = os.environ["DATABASE_URL"].rsplit("/", 1)[1]
    with psycopg.connect(_admin_url(), autocommit=True) as conn:
        conn.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        conn.execute(f'CREATE DATABASE "{name}"')
    reset_engine()
    cfg = Config(os.path.join(HERE, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(HERE, "alembic"))
    command.upgrade(cfg, "head")  # migrations are exercised by every test run
    yield


@pytest.fixture(autouse=True)
def clean(database):
    with engine().begin() as conn:
        tables = conn.execute(text("select tablename from pg_tables where schemaname='public' and tablename <> 'alembic_version'")).scalars().all()
        conn.execute(text("TRUNCATE " + ", ".join(f'"{t}"' for t in tables) + " CASCADE"))
    yield


@pytest.fixture
def db():
    s = SessionLocal()
    yield s
    s.close()


@pytest.fixture
def owner(db):
    return bootstrap.create_owner_with_workspace(db, f"owner-{uuid.uuid4().hex[:6]}@test.local", PASSWORD, "Owner")


@pytest.fixture
def principal(owner):
    return Principal(user_id=owner.id, workspace_id=owner.workspace_id, email=owner.email, display_name="Owner",
                     session_id=uuid.uuid4(), csrf_token="x")


@pytest.fixture
def client(owner):
    from app.main import create_app

    c = TestClient(create_app())
    r = c.post("/api/v1/auth/login", json={"email": owner.email, "password": PASSWORD})
    assert r.status_code == 200, r.text
    c.headers["X-CSRF-Token"] = c.cookies.get("caw_csrf")
    return c


class FakeTransport:
    name = "fake"

    def __init__(self):
        self.sent = []
        self.next = []

    def submit(self, mime, mail_from, rcpt, on_phase, **kw):
        on_phase("connecting")
        on_phase("envelope")
        on_phase("transmitting")
        self.sent.append((rcpt, mime))
        return self.next.pop(0) if self.next else dispatch.SubmitResult("accepted", 250, "2.0.0", "OK")


@pytest.fixture
def transport():
    t = FakeTransport()
    dispatch.set_transport(t)
    yield t
    dispatch.set_transport(None)
