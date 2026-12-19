# Ledger API

A double-entry ledger API where money transfers stay correct under concurrent requests and retries. Built with FastAPI and PostgreSQL.

**Live demo:** _coming soon_ · **Docs:** `/docs` (interactive Swagger UI)

## Why this project

Moving money is the classic place where backend bugs hurt: two requests at the same moment can both spend the same balance, and a client retrying after a network failure can move money twice. This project is built around solving both problems properly, and proving the fixes with tests.

## Features

- **Double-entry ledger:** every transfer writes one negative and one positive ledger entry, so entries always sum to zero and every balance can be proven from history.
- **Safe concurrent transfers:** both account rows are locked (`SELECT ... FOR UPDATE`, always in id order to avoid deadlocks) before a balance is checked or changed.
- **Idempotent requests:** a client-supplied idempotency key means retries never move money twice. Same key and same details returns the original transfer, and same key with different details returns `409`. A database `UNIQUE` constraint backs this up.
- **Auth and ownership:** JWT login with bcrypt-hashed passwords. You can only see and spend from your own accounts, and other people's accounts return `404`.
- **Cursor pagination** for ledger history (fast and stable, with no duplicates or skipped rows).
- **Migrations** with Alembic, **19 automated tests**, **CI** on every push, and a **Dockerized** setup.

## The race condition I found and fixed

I first wrote the naive version (read balance, check, write back) and load-tested it with 30 simultaneous transfers of ₹100 from an account holding ₹1,000. Only 10 should succeed.

| | Succeeded | Sender balance | Receiver balance |
|---|---|---|---|
| Correct answer | 10 | 0 | 100,000 paise |
| **Before** (no locking) | **30** | **70,000** | **30,000** |
| **After** (row locking) | **10** | **0** | **100,000** |

Without locking, all 30 requests read the same starting balance, all passed the "enough money" check, and their updates overwrote each other (a lost update). The ledger entries recorded 30 transfers while the stored balances only reflected a few of them. A query comparing each balance with the sum of its entries exposed the corruption. Locking the rows makes concurrent transfers take turns.

The same test later exposed connection-pool exhaustion at 100 simultaneous requests, which I fixed by sizing the pool to match the server's worker threads. The concurrency tests are part of the automated suite, and they fail if the lock is removed.

## How a transfer works

```mermaid
sequenceDiagram
    participant C as Client
    participant A as API
    participant D as PostgreSQL
    C->>A: POST /transfers (JWT, idempotency key)
    A->>A: Verify the sender account belongs to the user
    A->>D: Lock both accounts (FOR UPDATE, in id order)
    A->>D: Has this idempotency key been used?
    alt Key already used
        A-->>C: Return the original transfer (or 409 if details differ)
    else New key
        A->>A: Check sufficient funds
        A->>D: Update balances, insert transfer and two ledger entries
        A->>D: COMMIT (all of it, or nothing)
        A-->>C: 201 Created
    end
```

## Data model

- `users`: email and password hash
- `accounts`: owner, balance, and an `is_system` flag for the Bank account (the only account allowed to go negative, which is how money enters the system)
- `transfers`: from, to, amount, and a unique idempotency key
- `ledger_entries`: the permanent, append-only history, with two rows per transfer

Money is stored as **integers in paise** (₹1 = 100), never floats.

## API overview

| Method | Path | Purpose |
|---|---|---|
| POST | `/auth/register` | Create a user |
| POST | `/auth/login` | Get a JWT |
| GET | `/auth/me` | Current user |
| POST | `/accounts` | Create an account |
| GET | `/accounts` | List your accounts |
| GET | `/accounts/{id}` | Get one of your accounts |
| GET | `/accounts/{id}/entries` | Ledger history (cursor-paginated: `limit`, `before_id`) |
| POST | `/accounts/{id}/deposit` | **Demo only:** move play money from the Bank into your account (max ₹10,000 per deposit) |
| POST | `/transfers` | Transfer money between accounts |

## Run it locally

Requires Docker.

```bash
cp .env.example .env
# edit .env: set POSTGRES_PASSWORD and a random JWT_SECRET, for example:
#   python3 -c "import secrets; print(secrets.token_hex(32))"
docker compose up --build
```

Then open http://127.0.0.1:8000/docs. Migrations run automatically on start, and the Bank account is created by a migration.

## Run the tests

```bash
python3.12 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
docker compose up -d db
docker exec -it ledger-db psql -U ledger -d ledger -c "CREATE DATABASE ledger_test;"
pytest -v
```

The tests use a separate `ledger_test` database (and refuse to run against any other), so they never touch real data. If your database credentials differ from the defaults, set `TEST_DATABASE_URL`.

## Tech stack

Python 3.12 · FastAPI · PostgreSQL 16 · SQLAlchemy 2 · Alembic · Pydantic · JWT (PyJWT) · bcrypt · pytest · Docker Compose · GitHub Actions

## Known limitations and next steps

- The deposit endpoint is a demo stand-in for a real payment provider.
- Single currency, no refresh tokens, and no rate limiting yet.
- The history query would be faster with an index on `(account_id, id)`.