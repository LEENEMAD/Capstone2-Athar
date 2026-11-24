"""Create an administrator account from the server's terminal.

    cd ATHAR-web/backend
    python -m app.create_admin

The website has no sign-up page, so the first admin has to be made here.
After that, admins create every other account from the Admin page.
"""

import getpass
import re
import sys
import time

from .auth import USERNAME_PATTERN, hash_password, password_problem
from .db import audit, connect, db_path


def main() -> int:
    print(f"Database: {db_path()}")
    username = input("Admin username: ").strip()
    if not re.fullmatch(USERNAME_PATTERN, username):
        print("Username must be 3-32 characters: letters, digits, dot, dash or underscore.")
        return 1

    password = getpass.getpass("Password (not shown): ")
    problem = password_problem(password, username)
    if problem:
        print(problem)
        return 1
    if getpass.getpass("Repeat password: ") != password:
        print("Passwords do not match.")
        return 1

    with connect() as conn:
        if conn.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone():
            print("That username already exists.")
            return 1
        conn.execute(
            """INSERT INTO users (username, password_hash, role, is_active, must_change_password, created_at)
               VALUES (?, ?, 'admin', 1, 0, ?)""",
            (username, hash_password(password), int(time.time())),
        )
        audit(conn, "create_user:admin", "success", actor="terminal", target=username)
    print(f"Admin '{username}' created. Sign in on the website.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
