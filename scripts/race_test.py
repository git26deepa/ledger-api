import uuid
from concurrent.futures import ThreadPoolExecutor

from helpers import balance, create_account, deposit, new_user, transfer

START = 100_000   # Rs 1,000 in paise
AMOUNT = 10_000   # Rs 100 in paise
REQUESTS = 100


def main():
    run = uuid.uuid4().hex[:8]
    headers = new_user("race")
    sender = create_account(headers, f"race-sender-{run}")
    receiver = create_account(headers, f"race-receiver-{run}")

    status = deposit(headers, sender, START, f"fund-{run}")
    assert status == 201, f"Funding failed with status {status}"

    with ThreadPoolExecutor(max_workers=REQUESTS) as pool:
        futures = [
            pool.submit(transfer, headers, sender, receiver, AMOUNT, f"race-{run}-{i}")
            for i in range(REQUESTS)
        ]
        statuses = [f.result()[0] for f in futures]

    succeeded = statuses.count(201)
    rejected = statuses.count(422)
    other = len(statuses) - succeeded - rejected
    sender_balance = balance(headers, sender)
    receiver_balance = balance(headers, receiver)

    print(f"Succeeded: {succeeded}   (correct answer: {START // AMOUNT})")
    print(f"Rejected (insufficient funds): {rejected}   Other errors: {other}")
    print(f"Sender balance:   {sender_balance}   (correct answer: 0)")
    print(f"Receiver balance: {receiver_balance}   (correct answer: {START})")
    ok = (
        succeeded == START // AMOUNT
        and sender_balance == 0
        and receiver_balance == START
        and other == 0
    )
    print("RESULT:", "correct" if ok else "BUG - the books are wrong.")


if __name__ == "__main__":
    main()