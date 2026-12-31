import os
import tempfile

# Must be set before any app module is imported
_db_file = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_db_file.close()
TEST_DB_PATH = _db_file.name
TEST_DB_URL = f"sqlite:///{TEST_DB_PATH}"

_upload_dir = tempfile.mkdtemp(prefix="dispatch_test_uploads_")

# Set TEST_POSTGRES_URL to run the whole suite against PostgreSQL instead of SQLite (CI does both).
PG_URL = os.environ.get("TEST_POSTGRES_URL", "")
if PG_URL:
    TEST_DB_URL = PG_URL

os.environ["DATABASE_URL"] = TEST_DB_URL
os.environ["SECRET_KEY"] = "test-secret-key-not-for-production"
os.environ["UPLOAD_DIR"] = _upload_dir

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from fastapi.testclient import TestClient

# Patch the module-level engine before main.py imports it so lifespan uses the test DB
import app.database as _db_module

TEST_ENGINE = create_engine(TEST_DB_URL, **(_db_module.engine_options(TEST_DB_URL) if PG_URL
                                            else {"connect_args": {"check_same_thread": False}}))
_db_module.engine = TEST_ENGINE
_db_module.SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=TEST_ENGINE)

from app.database import Base, get_db
from app.main import app
from app.models.models import User, UserRole
from app.security import hash_password


def override_get_db():
    db = _db_module.SessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(scope="session", autouse=True)
def setup_db():
    if PG_URL:
        Base.metadata.drop_all(bind=TEST_ENGINE)   # leftovers from an interrupted run
    Base.metadata.create_all(bind=TEST_ENGINE)
    db = _db_module.SessionLocal()
    db.add(User(
        email="admin@test.com",
        name="Test Admin",
        password_hash=hash_password("adminpass"),
        role=UserRole.admin,
    ))
    db.add(User(
        email="tech@test.com",
        name="Test Tech",
        password_hash=hash_password("techpass"),
        role=UserRole.technician,
    ))
    db.commit()
    db.close()
    yield
    Base.metadata.drop_all(bind=TEST_ENGINE)
    TEST_ENGINE.dispose()
    os.unlink(TEST_DB_PATH)


@pytest.fixture(scope="session")
def client(setup_db):
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app, raise_server_exceptions=True) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def _reset_rate_limits():
    """The rate limiter's in-memory store lives for the whole pytest process; without this, tests that
    log in / hit limited routes would be rationed by earlier tests. Rate limiting itself is covered in
    test_rate_limiting.py, which re-enables its own limits."""
    from app.ratelimit import limiter
    from app.apikeys import reset_rate_limits as reset_api_key_limits
    limiter.reset()
    reset_api_key_limits()
    yield
    limiter.reset()
    reset_api_key_limits()  # also after: session-scoped fixtures (admin login) run before the next test's reset


@pytest.fixture(scope="session")
def admin_headers(client):
    r = client.post("/api/auth/login", json={"email": "admin@test.com", "password": "adminpass"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="session")
def tech_headers(client):
    r = client.post("/api/auth/login", json={"email": "tech@test.com", "password": "techpass"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def activate_portal(email: str) -> None:
    """As if the client had replaced the password they were given; until then the portal refuses everything else."""
    from app.models.models import ClientPortalUser
    with _db_module.SessionLocal() as db:
        db.query(ClientPortalUser).filter(ClientPortalUser.email == email).update({"must_change_password": False})
        db.commit()


@pytest.fixture()
def client_no_seed():
    """Fresh DB with no users — used for setup wizard tests."""
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    path = tmp.name
    url = f"sqlite:///{path}"

    engine = create_engine(url, connect_args={"check_same_thread": False})
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override
    with TestClient(app, raise_server_exceptions=True) as c:
        yield c
    app.dependency_overrides.pop(get_db, None)
    Base.metadata.drop_all(bind=engine)
    engine.dispose()
    os.unlink(path)
