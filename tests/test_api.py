def register_and_login(client, email="user@example.com", password="password12345"):
    r = client.post("/auth/register", json={"email": email, "password": password})
    assert r.status_code == 201
    r = client.post("/auth/login", data={"username": email, "password": password})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def create_account(client, headers, name="acct"):
    r = client.post("/accounts", json={"owner_name": name}, headers=headers)
    assert r.status_code == 201
    return r.json()["id"]


def deposit(client, headers, account_id, amount, key):
    return client.post(
        f"/accounts/{account_id}/deposit",
        json={"amount": amount, "idempotency_key": key},
        headers=headers,
    )


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_duplicate_email_gives_409(client):
    register_and_login(client, "dup@example.com")
    r = client.post("/auth/register", json={"email": "dup@example.com", "password": "password12345"})
    assert r.status_code == 409


def test_wrong_password_gives_401(client):
    register_and_login(client, "pw@example.com")
    r = client.post("/auth/login", data={"username": "pw@example.com", "password": "wrong-password"})
    assert r.status_code == 401


def test_endpoints_require_login(client):
    assert client.get("/accounts").status_code == 401
    assert client.post("/accounts", json={"owner_name": "x"}).status_code == 401
    assert client.post("/transfers", json={}).status_code == 401


def test_cannot_see_someone_elses_account(client):
    alice = register_and_login(client, "alice@example.com")
    bob = register_and_login(client, "bob@example.com")
    alice_account = create_account(client, alice, "alice")

    assert client.get(f"/accounts/{alice_account}", headers=bob).status_code == 404
    assert client.get("/accounts", headers=bob).json() == []


def test_cannot_send_from_someone_elses_account(client):
    alice = register_and_login(client, "alice@example.com")
    bob = register_and_login(client, "bob@example.com")
    alice_account = create_account(client, alice, "alice")
    bob_account = create_account(client, bob, "bob")
    assert deposit(client, alice, alice_account, 5000, "d1").status_code == 201

    r = client.post(
        "/transfers",
        json={"from_account_id": alice_account, "to_account_id": bob_account,
              "amount": 100, "idempotency_key": "evil-1"},
        headers=bob,
    )
    assert r.status_code == 404


def test_can_send_money_to_someone_elses_account(client):
    alice = register_and_login(client, "alice@example.com")
    bob = register_and_login(client, "bob@example.com")
    alice_account = create_account(client, alice, "alice")
    bob_account = create_account(client, bob, "bob")
    assert deposit(client, alice, alice_account, 5000, "d1").status_code == 201

    r = client.post(
        "/transfers",
        json={"from_account_id": alice_account, "to_account_id": bob_account,
              "amount": 1200, "idempotency_key": "pay-1"},
        headers=alice,
    )
    assert r.status_code == 201
    assert client.get(f"/accounts/{bob_account}", headers=bob).json()["balance"] == 1200


def test_deposit_then_transfer_updates_balances(client):
    h = register_and_login(client)
    a = create_account(client, h, "a")
    b = create_account(client, h, "b")
    assert deposit(client, h, a, 50000, "d1").status_code == 201

    r = client.post(
        "/transfers",
        json={"from_account_id": a, "to_account_id": b, "amount": 20000, "idempotency_key": "t1"},
        headers=h,
    )
    assert r.status_code == 201
    assert client.get(f"/accounts/{a}", headers=h).json()["balance"] == 30000
    assert client.get(f"/accounts/{b}", headers=h).json()["balance"] == 20000


def test_overdraft_gives_422(client):
    h = register_and_login(client)
    a = create_account(client, h, "a")
    b = create_account(client, h, "b")
    assert deposit(client, h, a, 1000, "d1").status_code == 201

    r = client.post(
        "/transfers",
        json={"from_account_id": a, "to_account_id": b, "amount": 5000, "idempotency_key": "t1"},
        headers=h,
    )
    assert r.status_code == 422


def test_deposit_over_the_cap_gives_422(client):
    h = register_and_login(client)
    a = create_account(client, h, "a")
    assert deposit(client, h, a, 1_000_001, "d1").status_code == 422


def test_entries_pagination_has_no_duplicates(client):
    h = register_and_login(client)
    acct = create_account(client, h, "main")
    for i in range(5):
        assert deposit(client, h, acct, 100, f"d{i}").status_code == 201

    seen = []
    before_id = None
    while True:
        params = {"limit": 2}
        if before_id is not None:
            params["before_id"] = before_id
        page = client.get(f"/accounts/{acct}/entries", params=params, headers=h).json()
        seen.extend(item["id"] for item in page["items"])
        before_id = page["next_before_id"]
        if before_id is None:
            break

    assert len(seen) == 5
    assert len(set(seen)) == 5
    assert seen == sorted(seen, reverse=True)


def test_unknown_email_gives_401(client):
    r = client.post("/auth/login", data={"username": "nobody@example.com", "password": "whatever12345"})
    assert r.status_code == 401


def test_expired_token_gives_401(client):
    from datetime import datetime, timedelta, timezone

    import jwt

    from app.config import JWT_SECRET

    headers = register_and_login(client, "expired@example.com")
    user_id = client.get("/auth/me", headers=headers).json()["id"]
    expired = jwt.encode(
        {"sub": str(user_id), "exp": datetime.now(timezone.utc) - timedelta(minutes=1)},
        JWT_SECRET,
        algorithm="HS256",
    )
    r = client.get("/auth/me", headers={"Authorization": f"Bearer {expired}"})
    assert r.status_code == 401


def test_token_signed_with_wrong_secret_gives_401(client):
    from datetime import datetime, timedelta, timezone

    import jwt

    headers = register_and_login(client, "forged@example.com")
    user_id = client.get("/auth/me", headers=headers).json()["id"]
    forged = jwt.encode(
        {"sub": str(user_id), "exp": datetime.now(timezone.utc) + timedelta(minutes=30)},
        "an-attackers-guess-of-the-secret-0123456789",
        algorithm="HS256",
    )
    r = client.get("/auth/me", headers={"Authorization": f"Bearer {forged}"})
    assert r.status_code == 401
