import uuid
from concurrent.futures import ThreadPoolExecutor

import requests

BASE = "http://127.0.0.1:8000"
BANK_ID = 6
START = 100_000
AMOUNT = 10_000
RETRIES = 10


def create_account(name):
    r = requests.post(f"{BASE}/accounts", json={"owner_name": name})
    r.raise_for_status()
    return r.json()["id"]


def transfer(from_id, to_id, amount, key):
    r = requests.post(
        f"{BASE}/transfers",
        json={
            "from_account_id": from_id,
            "to_account_id": to_id,
            "amount": amount,
            "idempotency_key": key,
        },
    )
    return r.status_code, r.json()


def balance(account_id):
    return requests.get(f"{BASE}/accounts/{account_id}").json()["balance"]


def main():
    run = uuid.uuid4().hex[:8]
    sender = create_account(f"idem-sender-{run}")
    receiver = create_account(f"idem-receiver-{run}")
    status, _ = transfer(BANK_ID, sender, START, f"fund-{run}")
    assert status == 201, f"Funding failed with status {status}"

    key = f"same-key-{run}"
    with ThreadPoolExecutor(max_workers=RETRIES) as pool:
        futures = [
            pool.submit(transfer, sender, receiver, AMOUNT, key)
            for _ in range(RETRIES)
        ]
        results = [f.result() for f in futures]

    statuses = [s for s, _ in results]
    transfer_ids = {body.get("id") for s, body in results if s == 201}
    print(f"Same request sent {RETRIES} times at once")
    print(f"Status codes: {sorted(set(statuses))}   (all should be 201)")
    print(f"Distinct transfers created: {len(transfer_ids)}   (correct answer: 1)")
    print(f"Sender balance: {balance(sender)}   (correct answer: {START - AMOUNT})")
    print(f"Receiver balance: {balance(receiver)}   (correct answer: {AMOUNT})")

    status, _ = transfer(sender, receiver, AMOUNT * 2, key)
    print(f"Same key, different amount -> {status}   (correct answer: 409)")

    ok = (
        set(statuses) == {201}
        and len(transfer_ids) == 1
        and balance(sender) == START - AMOUNT
        and balance(receiver) == AMOUNT
        and status == 409
    )
    print("RESULT:", "correct" if ok else "BUG")


if __name__ == "__main__":
    main()