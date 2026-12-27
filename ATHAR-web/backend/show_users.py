"""Read-only view of the accounts table, for testing evidence.

    cd ATHAR-web/backend
    python show_users.py

Shows each account's lock state and the start of its password hash.
It never prints a password, and it never changes anything.
"""

import time

from app.db import connect, db_path


def when(seconds):
    if not seconds:
        return "-"
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(seconds))


def main():
    now = int(time.time())
    print(f"Database: {db_path()}")
    print(f"Now:      {when(now)}\n")

    head = f"{'username':<14}{'role':<7}{'active':<8}{'failed':<8}{'locked until':<22}{'password hash (start)'}"
    print(head)
    print("-" * len(head))

    with connect() as conn:
        rows = conn.execute(
            "SELECT username, role, is_active, failed_attempts, locked_until, password_hash "
            "FROM users ORDER BY role, username COLLATE NOCASE"
        ).fetchall()

    for r in rows:
        locked = r["locked_until"]
        if locked and locked > now:
            state = f"{when(locked)}  LOCKED"
        elif locked:
            state = f"{when(locked)}  expired"
        else:
            state = "-"
        print(f"{r['username']:<14}{r['role']:<7}{'yes' if r['is_active'] else 'no':<8}"
              f"{r['failed_attempts']:<8}{state:<22}{r['password_hash'][:38]}...")

    print(f"\n{len(rows)} accounts. Passwords are stored only as Argon2id hashes.")


if __name__ == "__main__":
    main()
