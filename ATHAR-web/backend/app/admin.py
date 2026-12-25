"""Administrator endpoints: manage accounts and read the audit log.

There is no self-registration. Administrators create every account with a
temporary password, and the user must replace it at first sign-in.
"""

import sqlite3
import time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import BaseModel, Field

from .auth import (MAX_PASSWORD, USERNAME_PATTERN, client_ip, hash_password,
                   password_problem, require_admin)
from .db import audit, connect

router = APIRouter(prefix="/api/admin", tags=["admin"])

Role = Literal["admin", "user"]


class UserOut(BaseModel):
    id: int
    username: str
    role: Role
    is_active: bool
    must_change_password: bool
    locked: bool
    created_at: int
    last_login_at: int | None


class CreateUserRequest(BaseModel):
    username: str = Field(pattern=USERNAME_PATTERN)
    password: str = Field(min_length=1, max_length=MAX_PASSWORD)
    role: Role = "user"


class UpdateUserRequest(BaseModel):
    role: Role | None = None
    is_active: bool | None = None
    unlock: bool = False


class ResetPasswordRequest(BaseModel):
    new_password: str = Field(min_length=1, max_length=MAX_PASSWORD)


class AuditEntry(BaseModel):
    id: int
    at: int
    actor: str | None
    action: str
    target: str | None
    ip: str | None
    outcome: str


def _user_out(row) -> dict:
    return {
        "id": row["id"], "username": row["username"], "role": row["role"],
        "is_active": bool(row["is_active"]),
        "must_change_password": bool(row["must_change_password"]),
        "locked": bool(row["locked_until"] and row["locked_until"] > time.time()),
        "created_at": row["created_at"], "last_login_at": row["last_login_at"],
    }


def _get_user(conn, user_id: int):
    row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="User not found.")
    return row


@router.get("/users", response_model=list[UserOut])
def list_users(admin: dict = Depends(require_admin)):
    with connect() as conn:
        rows = conn.execute("SELECT * FROM users ORDER BY role, username COLLATE NOCASE").fetchall()
    return [_user_out(r) for r in rows]


@router.post("/users", response_model=UserOut, status_code=201)
def create_user(body: CreateUserRequest, request: Request, admin: dict = Depends(require_admin)):
    problem = password_problem(body.password, body.username)
    if problem:
        raise HTTPException(status_code=400, detail=problem)
    with connect() as conn:
        try:
            cur = conn.execute(
                """INSERT INTO users (username, password_hash, role, is_active, must_change_password, created_at)
                   VALUES (?, ?, ?, 1, 1, ?)""",
                (body.username, hash_password(body.password), body.role, int(time.time())),
            )
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=409, detail="That username is already taken.")
        audit(conn, f"create_user:{body.role}", "success", actor=admin["username"],
              target=body.username, ip=client_ip(request))
        row = _get_user(conn, cur.lastrowid)
    return _user_out(row)


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(body: UpdateUserRequest, request: Request, user_id: int = Path(ge=1),
                admin: dict = Depends(require_admin)):
    # An admin cannot demote or disable themselves, so there is always at
    # least one active admin left.
    if user_id == admin["id"] and (body.role not in (None, "admin") or body.is_active is False):
        raise HTTPException(status_code=400, detail="You can't change your own role or disable your own account.")
    with connect() as conn:
        target = _get_user(conn, user_id)
        changes = []
        if body.role is not None and body.role != target["role"]:
            conn.execute("UPDATE users SET role = ? WHERE id = ?", (body.role, user_id))
            changes.append(f"role:{body.role}")
        if body.is_active is not None and bool(body.is_active) != bool(target["is_active"]):
            conn.execute("UPDATE users SET is_active = ? WHERE id = ?", (int(body.is_active), user_id))
            if not body.is_active:
                conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
            changes.append("enable" if body.is_active else "disable")
        if body.unlock:
            conn.execute("UPDATE users SET failed_attempts = 0, locked_until = NULL WHERE id = ?", (user_id,))
            changes.append("unlock")
        for change in changes:
            audit(conn, f"update_user:{change}", "success", actor=admin["username"],
                  target=target["username"], ip=client_ip(request))
        row = _get_user(conn, user_id)
    return _user_out(row)


@router.post("/users/{user_id}/reset-password", response_model=UserOut)
def reset_password(body: ResetPasswordRequest, request: Request, user_id: int = Path(ge=1),
                   admin: dict = Depends(require_admin)):
    if user_id == admin["id"]:
        raise HTTPException(status_code=400, detail="Use Change password for your own account.")
    with connect() as conn:
        target = _get_user(conn, user_id)
        problem = password_problem(body.new_password, target["username"])
        if problem:
            raise HTTPException(status_code=400, detail=problem)
        conn.execute(
            """UPDATE users SET password_hash = ?, must_change_password = 1,
                   failed_attempts = 0, locked_until = NULL WHERE id = ?""",
            (hash_password(body.new_password), user_id),
        )
        conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
        audit(conn, "reset_password", "success", actor=admin["username"],
              target=target["username"], ip=client_ip(request))
        row = _get_user(conn, user_id)
    return _user_out(row)


@router.get("/audit", response_model=list[AuditEntry])
def audit_log(limit: int = Query(default=200, ge=1, le=1000), admin: dict = Depends(require_admin)):
    with connect() as conn:
        rows = conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]
