import uuid
from concurrent.futures import ThreadPoolExecutor

from helpers import balance, create_account, deposit, new_user, transfer

START = 100_000
AMOUNT = 10_000
RETRIES = 10


def main():
    run = uuid.uuid4().hex[:8]
    headers = new_user("idem")
    sender = create_account(headers, f"idem-sender-{run}")
    receiver = create_account(headers, f"idem-receiver-{run}")
    status = deposit(headers, sender, START, f"fund-{run}")
    assert status == 201, f"Funding failed with status {status}"

    key = f"same-key-{run}"
    with ThreadPoolExecutor(max_workers=RETRIES) as pool:
        futures = [
            pool.submit(transfer, headers, sender, receiver, AMOUNT, key)
            for _ in range(RETRIES)
        ]
        results = [f.result() for f in futures]

    statuses = [s for s, _ in results]
    transfer_ids = {body.get("id") for s, body in results if s == 201}
    sender_balance = balance(headers, sender)
    receiver_balance = balance(headers, receiver)
    print(f"Same request sent {RETRIES} times at once")
    print(f"Status codes: {sorted(set(statuses))}   (all should be 201)")
    print(f"Distinct transfers created: {len(transfer_ids)}   (correct answer: 1)")
    print(f"Sender balance: {sender_balance}   (correct answer: {START - AMOUNT})")
    print(f"Receiver balance: {receiver_balance}   (correct answer: {AMOUNT})")

    conflict_status, _ = transfer(headers, sender, receiver, AMOUNT * 2, key)
    print(f"Same key, different amount -> {conflict_status}   (correct answer: 409)")

    ok = (
        set(statuses) == {201}
        and len(transfer_ids) == 1
        and sender_balance == START - AMOUNT
        and receiver_balance == AMOUNT
        and conflict_status == 409
    )
    print("RESULT:", "correct" if ok else "BUG")


if __name__ == "__main__":
    main()