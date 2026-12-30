# ATHAR Web (أثر) — v0.3

React + FastAPI interface for ATHAR (أثر). It serves the team's real outputs,
not mock data:

| Source | File |
| --- | --- |
| Phase 3 (locked final blend) | `experiments/blends/rankings/selected_diseases.csv` |
| Phase 4 (explanations) | `experiments/explanations/athar_explanations.json` |
| Phase 5 (optional) | `experiments/phase5/athar_phase5.json` |

Copies live in `backend/data/`. The backend only **reads** them; it never runs
or retrains the model. Answering a request is therefore a lookup, not an
inference, and nothing the web application does can change a result.

## A standalone folder

This folder replaces the earlier prototype (`ATHAR-interfaces-base`). It runs on
its own: the data files it needs are copied into `backend/data/`.

When the team updates Phase 3, 4 or 5, copy the new files over those, or set
`ATHAR_ROOT` to the ATHAR repository path to read them from there directly.

## Phase 5 results

After running Phase 5 (`src/phase5/README.md`), copy
`experiments/phase5/athar_phase5.json` into `backend/data/` and restart the API.
The candidate page then shows the written explanation, each claim with its
validation status and quote, the literature and the confidence indicator, and
the results table shows each candidate's confidence.

**Only candidates with a validated Phase 5 explanation are served.** Phase 5
currently covers the five best-ranked candidates for each disease, so a disease
list shows those five rather than all ten. This is deliberate: before the
filter, unanalysed candidates appeared with an empty flags column, which reads
as "analysed and found unsupported" rather than "not analysed yet". The filter
is driven by the data, so candidates appear automatically as coverage grows.

When no Phase 5 file is loaded at all, the full ranking is served instead, so a
checkout without Phase 5 still works.

## Run the API

Use `py` on Windows and `python3` on macOS or Linux.

```bash
cd backend
py -m venv .venv
.venv\Scripts\Activate.ps1      # macOS / Linux: source .venv/bin/activate
pip install -r requirements.txt
py -m app.create_admin          # first time only: create the first admin
uvicorn app.main:app --reload --port 8000
```

## Accounts and roles

Everything except `/api/health` needs a signed-in user. There is no sign-up
page: the first admin is created from the terminal with `py -m app.create_admin`,
and admins create every other account from the **Accounts** page. Everyone can
change their own username and password on the **Profile** page.

| | User | Admin |
| --- | --- | --- |
| Search diseases, rankings, explanations, claims, literature | ✓ | ✓ |
| Change own username and password | ✓ | ✓ |
| Create accounts, change roles, disable, unlock, reset passwords | | ✓ |
| Read the activity log (sign-ins and account changes) | | ✓ |

Accounts live in `backend/data/athar_users.db` (SQLite, created automatically,
never committed). Set `ATHAR_DB_PATH` to keep it elsewhere.

- **Password storage:** Argon2id (`argon2-cffi`). Every hash has its own random
  salt stored inside the hash string, so equal passwords get different hashes.
- **Password policy:** at least 10 characters, at most 128, must not contain the
  username, and must use at least 5 different characters.
- **Temporary passwords:** a new or reset account must choose its own password
  at first sign-in before it can use anything else.
- **Sessions:** a random token in an `HttpOnly`, `Secure`, `SameSite=Strict`
  cookie scoped to `/api`, expiring after 8 hours. The database stores only its
  SHA-256, and sign-out deletes it on the server. A password change, reset or
  disabled account ends that user's other sessions.
- **Brute force:** 5 wrong passwords lock an account for 15 minutes; one IP gets
  20 sign-in attempts per 5 minutes (429 after that). Every failure returns the
  same message, and an unknown username still triggers a dummy hash check, so
  neither the wording nor the timing reveals whether an account exists.
- **Roles** are checked by the API on every request (`require_user`,
  `require_admin`), not only hidden in the interface. An admin cannot demote or
  disable their own account, so at least one admin always remains.
- **Cross-site requests:** besides `SameSite=Strict`, any request that changes
  data from an origin other than the frontend is refused with 403.
- **Audit log:** sign-ins, failures, lockouts, rate limiting and account changes
  with time, user and IP. Passwords are never logged.

Browsers accept `Secure` cookies on `http://localhost`. If you open the site
through another plain-HTTP address, set `ATHAR_COOKIE_SECURE=0` for testing only.

## Interactive API docs

The Swagger and ReDoc pages are **off by default**. Testing found them reachable
without signing in, which published the full endpoint map, including the admin
and audit endpoints, to an anonymous visitor. They are now created only when the
environment variable is set:

```bash
$env:ATHAR_ENABLE_DOCS="1"      # PowerShell, development only
uvicorn app.main:app --reload --port 8000
```

Without it, `/docs`, `/redoc` and `/openapi.json` return 404.

## Tests

```bash
cd backend
py -m pytest -q        # 28 tests
```

The test names correspond to the manual test cases in the project report, so
each control is covered twice and independently: by a person using the
interface, and by a test that runs without one. For example,
`test_account_locks_after_repeated_failures` covers the lockout,
`test_failed_sign_in_does_not_reveal_if_username_exists` the identical failure
message, `test_passwords_are_argon2id_with_a_unique_salt` the password storage,
and `test_session_cookie_is_httponly_secure_and_strict` the cookie attributes.

`backend/show_users.py` is a read-only helper that prints the accounts table, so
a state change such as a lock can be confirmed in storage and not only on screen.

## Run the web application

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. If the API runs on another port:
`$env:VITE_API_URL="http://127.0.0.1:8001/api"` (PowerShell) before `npm run dev`.

## API

| Method | Path | Returns |
| --- | --- | --- |
| GET | `/api/health` | status and number of diseases loaded (public) |
| POST | `/api/auth/login` · `/api/auth/logout` · `/api/auth/change-password` · `/api/auth/change-username` | sign in, sign out, change own password or username |
| GET | `/api/auth/me` | the signed-in user |
| GET, POST | `/api/admin/users` | list or create accounts (admin) |
| PATCH | `/api/admin/users/{id}` | role, enable/disable, unlock (admin) |
| POST | `/api/admin/users/{id}/reset-password` | set a new temporary password (admin) |
| GET | `/api/admin/audit?limit=` | activity log (admin) |
| GET | `/api/diseases?search=` | the 100 explained diseases with tier and validation stats |
| POST | `/api/predictions` | `{disease_id, limit<=10}` → top candidates for that disease |
| GET | `/api/candidates/{disease_id}__{drug_id}` | one candidate with its shared-gene evidence |

Notes on the data:

- `model_score` is the raw final-blend score. It can be negative and is only
  comparable inside one disease list. `relative_score` (0–1) is for drawing bars
  only.
- Only the 100 diseases in `selected_diseases.csv` are served. Ranking any other
  disease needs the processed graph files, which are not in the repository.
- `explanation`, `claims`, `literature` and `confidence` are filled from
  `athar_phase5.json` when present.
- An earlier Phase 4 export wrote `mechanisms_of_action` and the source columns
  as printed Polars Series text, and cut long mechanisms off with "…". The export
  now writes plain lists and the file has been regenerated, so the stored values
  are complete. The backend still parses the old format, so an older copy of the
  file is displayed correctly rather than breaking the page.

## Security in this version

- Input validation: disease IDs must match `EFO_/MONDO_` + 7 digits, `limit` is
  1–10, candidate IDs are parsed against strict patterns, and string parameters
  have maximum lengths. User input is never used as a file path.
- Sign-in, roles, sessions and audit logging: see *Accounts and roles* above.
- Interactive API documentation is off unless explicitly enabled.
- CORS limited to the local frontend, with credentials for the session cookie.
- `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer` and
  `Cache-Control: no-store` on every response.
- Frontend dependencies are pinned to exact versions. A dependency vulnerability
  found during development was resolved by raising the pinned version rather
  than relaxing the pin.
- Testing attempted SQL injection, stored and reflected cross-site scripting and
  path traversal against this application. All were refused, and the reasons are
  structural: queries pass user input as bound parameters, React escapes output
  and the code contains no `dangerouslySetInnerHTML`, and no user input ever
  reaches a file path.
- Still to do before deployment: HTTPS, and usage limits on anything that
  triggers Phase 5 model calls (the prompt-injection defences themselves live in
  `src/phase5/guards.py`).
