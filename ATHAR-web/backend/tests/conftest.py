"""Shared test setup: a throwaway user database and signed-in clients.

The environment variable is set before the app is imported, so the tests never
touch the real backend/data/athar_users.db.
"""

import os
import tempfile

os.environ["ATHAR_DB_PATH"] = os.path.join(tempfile.mkdtemp(prefix="athar-test-"), "users.db")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.auth import hash_password, login_limiter  # noqa: E402
from app.db import connect  # noqa: E402
from app.main import app  # noqa: E402

ADMIN = ("admin_test", "Admin-pass-2026!")
USER = ("user_test", "User-pass-2026!")


def make_client() -> TestClient:
    # https base URL so the Secure session cookie is sent back, like in a browser.
    return TestClient(app, base_url="https://testserver")


def login(username: str, password: str) -> TestClient:
    client = make_client()
    response = client.post("/api/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return client


def _reset_account(username: str, password: str, role: str) -> None:
    with connect() as conn:
        conn.execute("DELETE FROM users WHERE username = ?", (username,))
        conn.execute(
            """INSERT INTO users (username, password_hash, role, is_active, must_change_password, created_at)
               VALUES (?, ?, ?, 1, 0, 0)""",
            (username, hash_password(password), role),
        )


@pytest.fixture(autouse=True)
def fresh_accounts():
    login_limiter.reset()
    _reset_account(*ADMIN, "admin")
    _reset_account(*USER, "user")


@pytest.fixture
def anon():
    return make_client()


@pytest.fixture
def user_client():
    return login(*USER)


@pytest.fixture
def admin_client():
    return login(*ADMIN)
