import uuid

import requests

BASE = "http://127.0.0.1:8000"


def new_user(prefix="test"):
    """Register a fresh user, log in, and return auth headers."""
    email = f"{prefix}-{uuid.uuid4().hex[:8]}@example.com"
    password = "password12345"
    r = requests.post(f"{BASE}/auth/register", json={"email": email, "password": password})
    r.raise_for_status()
    r = requests.post(f"{BASE}/auth/login", data={"username": email, "password": password})
    r.raise_for_status()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def create_account(headers, name):
    r = requests.post(f"{BASE}/accounts", json={"owner_name": name}, headers=headers)
    r.raise_for_status()
    return r.json()["id"]


def deposit(headers, account_id, amount, key):
    r = requests.post(
        f"{BASE}/accounts/{account_id}/deposit",
        json={"amount": amount, "idempotency_key": key},
        headers=headers,
    )
    return r.status_code


def transfer(headers, from_id, to_id, amount, key):
    r = requests.post(
        f"{BASE}/transfers",
        json={
            "from_account_id": from_id,
            "to_account_id": to_id,
            "amount": amount,
            "idempotency_key": key,
        },
        headers=headers,
    )
    try:
        body = r.json()
    except ValueError:
        body = {"raw": r.text[:200]}
    return r.status_code, body


def balance(headers, account_id):
    r = requests.get(f"{BASE}/accounts/{account_id}", headers=headers)
    return r.json()["balance"]