"""Security tests for sign-in, sessions, roles and account management."""

from app.auth import COOKIE_NAME, LOGIN_FAILED, MAX_FAILED_ATTEMPTS
from app.db import connect
from conftest import ADMIN, USER, login, make_client


def _hash_of(username):
    with connect() as conn:
        return conn.execute("SELECT password_hash FROM users WHERE username = ?", (username,)).fetchone()[0]


def _create(admin_client, username, password="Temp-pass-4821", role="user"):
    response = admin_client.post("/api/admin/users",
                                 json={"username": username, "password": password, "role": role})
    assert response.status_code == 201, response.text
    return response.json()


# ------------------------------------------------------------ access control

def test_data_endpoints_need_sign_in(anon):
    assert anon.get("/api/health").status_code == 200
    assert anon.get("/api/diseases").status_code == 401
    assert anon.post("/api/predictions", json={"disease_id": "EFO_0000514", "limit": 3}).status_code == 401
    assert anon.get("/api/candidates/EFO_0000514__CHEMBL3137343").status_code == 401
    assert anon.get("/api/admin/users").status_code == 401


def test_normal_user_cannot_use_admin_endpoints(user_client):
    assert user_client.get("/api/admin/users").status_code == 403
    assert user_client.get("/api/admin/audit").status_code == 403
    response = user_client.post("/api/admin/users",
                                json={"username": "sneaky", "password": "Temp-pass-4821", "role": "admin"})
    assert response.status_code == 403


def test_admin_can_list_users(admin_client):
    names = [u["username"] for u in admin_client.get("/api/admin/users").json()]
    assert ADMIN[0] in names and USER[0] in names


# ---------------------------------------------------------- password storage

def test_passwords_are_argon2id_with_a_unique_salt(admin_client):
    _create(admin_client, "same_pw_a", "Shared-pass-777")
    _create(admin_client, "same_pw_b", "Shared-pass-777")
    hash_a, hash_b = _hash_of("same_pw_a"), _hash_of("same_pw_b")
    assert hash_a.startswith("$argon2id$")
    assert "Shared-pass-777" not in hash_a
    assert hash_a != hash_b  # same password, different random salt


def test_weak_passwords_are_rejected(admin_client):
    for weak in ["short", "aaaaaaaaaaaa", "weakuser-2026-x"]:
        response = admin_client.post("/api/admin/users",
                                     json={"username": "weakuser", "password": weak, "role": "user"})
        assert response.status_code == 400


# ------------------------------------------------------------------ sign-in

def test_session_cookie_is_httponly_secure_and_strict(anon):
    response = anon.post("/api/auth/login", json={"username": USER[0], "password": USER[1]})
    assert response.status_code == 200
    cookie = response.headers["set-cookie"].lower()
    assert COOKIE_NAME in cookie
    assert "httponly" in cookie and "secure" in cookie and "samesite=strict" in cookie
    assert response.json() == {"id": response.json()["id"], "username": USER[0],
                               "role": "user", "must_change_password": False}


def test_failed_sign_in_does_not_reveal_if_username_exists(anon):
    wrong_password = anon.post("/api/auth/login", json={"username": USER[0], "password": "Nope-nope-123"})
    unknown_user = anon.post("/api/auth/login", json={"username": "ghost_user", "password": "Nope-nope-123"})
    assert wrong_password.status_code == unknown_user.status_code == 401
    assert wrong_password.json()["detail"] == unknown_user.json()["detail"] == LOGIN_FAILED


def test_account_locks_after_repeated_failures(anon):
    for _ in range(MAX_FAILED_ATTEMPTS):
        anon.post("/api/auth/login", json={"username": USER[0], "password": "Wrong-pass-000"})
    # Even the right password is refused while the account is locked.
    response = anon.post("/api/auth/login", json={"username": USER[0], "password": USER[1]})
    assert response.status_code == 401


def test_admin_can_unlock_an_account(admin_client, anon):
    for _ in range(MAX_FAILED_ATTEMPTS):
        anon.post("/api/auth/login", json={"username": USER[0], "password": "Wrong-pass-000"})
    user = next(u for u in admin_client.get("/api/admin/users").json() if u["username"] == USER[0])
    assert user["locked"]
    assert admin_client.patch(f"/api/admin/users/{user['id']}", json={"unlock": True}).json()["locked"] is False
    assert anon.post("/api/auth/login", json={"username": USER[0], "password": USER[1]}).status_code == 200


def test_ip_rate_limit(anon):
    codes = [anon.post("/api/auth/login", json={"username": f"x{i}", "password": "Wrong-pass-000"}).status_code
             for i in range(25)]
    assert 429 in codes


def test_logout_ends_the_session_on_the_server(user_client):
    token = user_client.cookies.get(COOKIE_NAME)
    assert user_client.post("/api/auth/logout").status_code == 204
    # Replaying the old token no longer works, because the server deleted it.
    assert token
    replay = make_client().get("/api/diseases", headers={"Cookie": f"{COOKIE_NAME}={token}"})
    assert replay.status_code == 401


def test_forged_session_cookie_is_rejected(anon):
    response = anon.get("/api/diseases", headers={"Cookie": f"{COOKIE_NAME}=made-up-token"})
    assert response.status_code == 401


def test_requests_from_other_sites_are_blocked(user_client):
    response = user_client.post("/api/predictions", json={"disease_id": "EFO_0000514", "limit": 3},
                                headers={"Origin": "https://evil.example"})
    assert response.status_code == 403


# -------------------------------------------------------- account lifecycle

def test_new_user_must_replace_temporary_password(admin_client):
    _create(admin_client, "new_researcher", "Temp-pass-4821")
    client = login("new_researcher", "Temp-pass-4821")
    assert client.get("/api/auth/me").json()["must_change_password"] is True
    assert client.get("/api/diseases").status_code == 403

    bad = client.post("/api/auth/change-password",
                      json={"current_password": "Wrong-pass-000", "new_password": "My-own-pass-2026"})
    assert bad.status_code == 400
    good = client.post("/api/auth/change-password",
                       json={"current_password": "Temp-pass-4821", "new_password": "My-own-pass-2026"})
    assert good.status_code == 200 and good.json()["must_change_password"] is False
    assert client.get("/api/diseases").status_code == 200


def test_disabling_a_user_ends_their_sessions(admin_client, user_client):
    user = next(u for u in admin_client.get("/api/admin/users").json() if u["username"] == USER[0])
    assert admin_client.patch(f"/api/admin/users/{user['id']}", json={"is_active": False}).status_code == 200
    assert user_client.get("/api/diseases").status_code == 401
    assert make_client().post("/api/auth/login",
                              json={"username": USER[0], "password": USER[1]}).status_code == 401


def test_role_change_applies_immediately(admin_client, user_client):
    user = next(u for u in admin_client.get("/api/admin/users").json() if u["username"] == USER[0])
    admin_client.patch(f"/api/admin/users/{user['id']}", json={"role": "admin"})
    assert user_client.get("/api/admin/users").status_code == 200


def test_admin_cannot_lock_themselves_out(admin_client):
    me = admin_client.get("/api/auth/me").json()
    assert admin_client.patch(f"/api/admin/users/{me['id']}", json={"is_active": False}).status_code == 400
    assert admin_client.patch(f"/api/admin/users/{me['id']}", json={"role": "user"}).status_code == 400


def test_duplicate_usernames_are_rejected(admin_client):
    _create(admin_client, "dup_user")
    response = admin_client.post("/api/admin/users",
                                 json={"username": "DUP_USER", "password": "Temp-pass-4821", "role": "user"})
    assert response.status_code == 409


def test_reset_password_forces_a_change(admin_client, user_client):
    user = next(u for u in admin_client.get("/api/admin/users").json() if u["username"] == USER[0])
    response = admin_client.post(f"/api/admin/users/{user['id']}/reset-password",
                                 json={"new_password": "Reset-pass-9182"})
    assert response.status_code == 200 and response.json()["must_change_password"] is True
    assert user_client.get("/api/diseases").status_code == 401  # old session ended
    client = login(USER[0], "Reset-pass-9182")
    assert client.get("/api/diseases").status_code == 403


def test_user_can_rename_own_account(user_client, admin_client):
    wrong = user_client.post("/api/auth/change-username",
                             json={"new_username": "renamed_user", "current_password": "Wrong-pass-000"})
    assert wrong.status_code == 400
    taken = user_client.post("/api/auth/change-username",
                             json={"new_username": ADMIN[0], "current_password": USER[1]})
    assert taken.status_code == 409
    ok = user_client.post("/api/auth/change-username",
                          json={"new_username": "renamed_user", "current_password": USER[1]})
    assert ok.status_code == 200 and ok.json()["username"] == "renamed_user"
    assert user_client.get("/api/auth/me").json()["username"] == "renamed_user"
    assert login("renamed_user", USER[1]).get("/api/diseases").status_code == 200
    with connect() as conn:
        conn.execute("DELETE FROM users WHERE username = 'renamed_user'")


# --------------------------------------------------------------- audit log

def test_audit_log_records_events_without_passwords(admin_client, anon):
    anon.post("/api/auth/login", json={"username": USER[0], "password": "Secret-guess-55"})
    entries = admin_client.get("/api/admin/audit").json()
    assert any(e["action"] == "login" and e["outcome"] == "wrong_password" and e["actor"] == USER[0]
               for e in entries)
    assert all("Secret-guess-55" not in str(e) for e in entries)
