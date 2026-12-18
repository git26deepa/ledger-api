import uuid
from concurrent.futures import ThreadPoolExecutor

import requests

BASE = "http://127.0.0.1:8000"
BANK_ID = 6          # your Bank account id
START = 100_000      # Rs 1,000 in paise
AMOUNT = 10_000      # Rs 100 in paise
REQUESTS = 30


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
    return r.status_code


def balance(account_id):
    return requests.get(f"{BASE}/accounts/{account_id}").json()["balance"]


def main():
    run = uuid.uuid4().hex[:8]
    sender = create_account(f"race-sender-{run}")
    receiver = create_account(f"race-receiver-{run}")

    status = transfer(BANK_ID, sender, START, f"fund-{run}")
    assert status == 201, f"Funding failed with status {status}"

    with ThreadPoolExecutor(max_workers=REQUESTS) as pool:
        futures = [
            pool.submit(transfer, sender, receiver, AMOUNT, f"race-{run}-{i}")
            for i in range(REQUESTS)
        ]
        statuses = [f.result() for f in futures]

    succeeded = statuses.count(201)
    rejected = statuses.count(422)
    other = len(statuses) - succeeded - rejected
    sender_balance = balance(sender)
    receiver_balance = balance(receiver)

    print(f"Succeeded: {succeeded}   (correct answer: {START // AMOUNT})")
    print(f"Rejected (insufficient funds): {rejected}   Other errors: {other}")
    print(f"Sender balance:   {sender_balance}   (correct answer: 0)")
    print(f"Receiver balance: {receiver_balance}   (correct answer: {START})")
    total = sender_balance + receiver_balance
    print(f"Total money between them: {total}   (must stay {START})")
    if total != START or succeeded != START // AMOUNT:
        print("RESULT: BUG - the books are wrong.")
    else:
        print("RESULT: correct this time.")


if __name__ == "__main__":
    main()