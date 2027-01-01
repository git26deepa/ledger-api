# Ledger API

![CI](https://github.com/git26deepa/ledger-api/actions/workflows/ci.yml/badge.svg)

A double-entry ledger API where money transfers stay correct under concurrent requests and retries. Built with FastAPI and PostgreSQL.

**Live demo:** [https://ledger-api-dfg6.onrender.com/docs](https://ledger-api-dfg6.onrender.com/docs) (free hosting, so the first request after idle takes about a minute to wake up)

## Why this project

Moving money is the classic place where backend bugs hurt: two requests at the same moment can both spend the same balance, and a client retrying after a network failure can move money twice. This project is built around solving both problems properly, and proving the fixes with tests.

## Features

- **Double-entry ledger:** every transfer writes one negative and one positive ledger entry, so entries always sum to zero and every balance can be proven from history.
- **Safe concurrent transfers:** both account rows are locked (`SELECT ... FOR UPDATE`, always in id order to avoid deadlocks) before a balance is checked or changed.
- **Idempotent requests:** a client-supplied idempotency key means retries never move money twice. The same key with the same details returns the original transfer, and the same key with different details returns `409`. A database `UNIQUE` constraint backs this up.
- **Auth and ownership:** JWT login with bcrypt-hashed passwords. You can only see and spend from your own accounts, and other people's accounts return `404`.
- **Cursor pagination** for ledger history (fast and stable, with no duplicates or skipped rows).
- **Engineering basics:** Alembic migrations, 25 automated tests, CI on every push, a Dockerized setup, and a live deployment.

## The race condition I found and fixed

I first wrote the naive version (read balance, check, write back) and load-tested it with 30 simultaneous transfers of ₹100 from an account holding ₹1,000. Only 10 should succeed.

| | Succeeded | Sender balance (paise) | Receiver balance (paise) |
|---|---|---|---|
| Correct answer | 10 | 0 | 100,000 |
| **Before** (no locking) | **30** | **70,000** | **30,000** |
| **After** (row locking) | **10** | **0** | **100,000** |

Without locking, all 30 requests read the same starting balance, all passed the "enough money" check, and their updates overwrote each other (a lost update). The ledger entries recorded 30 transfers while the stored balances only reflected a few of them. A query comparing each balance with the sum of its entries exposed the corruption. Locking the rows makes concurrent transfers take turns.

Pushing the same test to 100 simultaneous requests exposed a second problem: connection-pool exhaustion (`QueuePool` timeouts), because the server could handle more concurrent requests than the database pool had connections. I sized the pool to match the server's worker threads and made it configurable through environment variables.

The concurrency tests are part of the automated suite, and they fail if the lock is removed.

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

## Design decisions

- **Money is stored as integers in paise** (₹1 = 100), never floats, so there are no rounding errors.
- **Locks are taken in account-id order.** Two opposite transfers (A to B and B to A) would otherwise each lock one account and wait forever for the other.
- **The idempotency check runs before the funds check,** so a retry of a transfer that already succeeded still gets its original answer instead of an "insufficient funds" error.
- **A database unique constraint backs up the idempotency logic,** so even requests that slip past the lock cannot create two transfers with the same key.
- **The locked rows replace any copy loaded earlier in the request** (`populate_existing`), so the balance check never uses a stale value.
- **Other people's accounts return `404`, not `403`,** so the API does not reveal which account ids exist.
- **The Bank account is the only one allowed to go negative.** Money enters the system as a transfer from the Bank, so every balance can always be traced back through the ledger.
- **Idempotency keys are scoped per user,** so two users can use the same key without colliding.

## Data model

- `users`: email and password hash
- `accounts`: owner, balance, and an `is_system` flag for the Bank account
- `transfers`: from, to, amount, and a unique idempotency key
- `ledger_entries`: the permanent, append-only history, with two rows per transfer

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
| GET | `/health` | Liveness check |

## Run it locally

Requires Docker.

```bash
cp .env.example .env
# edit .env: set POSTGRES_PASSWORD (use the same password inside DATABASE_URL)
# and a random JWT_SECRET, for example:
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

The tests use a separate `ledger_test` database (and refuse to run against any other), so they never touch real data. By default they connect as user `ledger` with password `ledger_pass`; set `TEST_DATABASE_URL` if your credentials differ.

The suite covers:
- transfer logic (ledger entries, insufficient funds, unknown accounts)
- idempotent replays and conflicting key reuse
- concurrent transfers that must never overspend, and concurrent retries that must create one transfer
- login, ownership rules, deposits, and pagination through the HTTP API

GitHub Actions runs the suite against a Postgres service container on every push and pull request.

## Configuration

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | SQLAlchemy connection string (`postgresql+psycopg://...`) |
| `JWT_SECRET` | Secret used to sign tokens |
| `JWT_EXPIRE_MINUTES` | Token lifetime (default 60) |
| `DB_POOL_SIZE`, `DB_MAX_OVERFLOW` | Connection pool size (defaults 20 and 30) |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | Used by Docker Compose for the local database |

## Deployment

The API runs as a Docker container on Render's free tier, with a Neon PostgreSQL database. On start, the container applies the Alembic migrations and then launches Uvicorn on the port the host provides.

## Project structure

```
app/
  main.py        FastAPI app and router registration
  config.py      Environment settings
  db.py          Engine, session, connection pool
  models.py      SQLAlchemy models
  schemas.py     Pydantic request and response models
  security.py    Password hashing and JWT helpers
  deps.py        Current-user dependency
  services.py    execute_transfer: locking, idempotency, ledger entries
  routers/       auth, accounts, transfers
migrations/      Alembic migrations (including the Bank account seed)
scripts/         Load-test scripts that reproduce the race condition
tests/           pytest suite
```

## Tech stack

Python 3.12 · FastAPI · PostgreSQL 16 · SQLAlchemy 2 · Alembic · Pydantic · JWT (PyJWT) · bcrypt · pytest · Docker Compose · GitHub Actions · Render · Neon

## Known limitations and next steps

- The deployed demo runs on free tiers, so the first request after a quiet period is slow. The deposit endpoint is open to anyone who registers, since it only moves play money.
- The deposit endpoint is a demo stand-in for a real payment provider.
- Single currency, no refresh tokens, and no rate limiting yet.
- Idempotency keys are stored with the transfers and never expire. A production system would keep them in a separate table with a retention window (for example 24 hours) and a cleanup job.
- There is no refund or reversal endpoint yet. Corrections would be new transfers in the opposite direction, since ledger entries are append-only (enforced by a database trigger).
- Auth is deliberately minimal: no rate limiting on login, no refresh tokens or token revocation, no email verification or password reset, and registration reveals whether an email is taken.
- The Docker image includes development dependencies, and migrations run at container start (fine for one instance; several instances would need migrations as a separate step). Docker Compose is intended for local development.
- There is no staging environment and no monitoring or alerting. Deploys go straight to production after a push to main, and rolling back code does not roll back database migrations.
- The app connects with a database role that can still run TRUNCATE-protected statements only because of triggers; a least-privilege role (no UPDATE, DELETE or TRUNCATE on ledger_entries) is a planned next layer.
- The app's database role could still drop the append-only triggers. A least-privilege role (no UPDATE, DELETE or TRUNCATE on ledger_entries) is a planned next layer.
