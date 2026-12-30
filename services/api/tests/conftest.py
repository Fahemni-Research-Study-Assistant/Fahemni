import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.accounts import current_user, require_access, skip_accounts
from app.database import engine, get_db
from app.main import app


@pytest.fixture(autouse=True)
def no_accounts(request):
    """Most tests are about one feature, not about whose record it is, so they skip signing in.
    test_accounts.py checks the real thing (marker `accounts`)."""
    if request.node.get_closest_marker("accounts"):
        yield
        return
    skip_accounts(app)
    try:
        yield
    finally:
        for dependency in (current_user, require_access):
            app.dependency_overrides.pop(dependency, None)


@pytest.fixture
def db():
    with engine.connect() as connection:
        transaction = connection.begin()

        try:
            with Session(
                bind=connection,
                expire_on_commit=False,
                join_transaction_mode="create_savepoint",
            ) as session:
                yield session
        finally:
            transaction.rollback()


@pytest.fixture
def client(db):
    def test_get_db():
        yield db

    app.dependency_overrides[get_db] = test_get_db

    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.pop(get_db, None)