"""Measure how well Gemini reads the ten sample bills.

Run:  python evaluate.py      (about 10 free requests)
"""

import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from config import HERE, MODEL
from gemini import AIError, make_client
from reader import prepare_image, read_bill
from store import BillError, parse_amount

FIELDS = ("company", "category", "amount", "currency", "bill_date", "due_date")
PAUSE = 4  # seconds between starting requests, to be gentle on the free per-minute limit


def same(field, got, right):
    if got is None or right is None:
        return got == right
    if field == "amount":
        return parse_amount(got) == parse_amount(right)
    return got.strip().casefold() == right.casefold()


def score(truth, read, pause=PAUSE):
    """Return {file: {field: (got, right)}} holding only the mistakes."""
    mistakes = {}
    answers = {}
    with ThreadPoolExecutor(3) as pool:
        for name in truth:
            answers[name] = pool.submit(read, name)
            time.sleep(pause)
    for name, right in truth.items():
        try:
            got = answers[name].result()
        except BillError as error:
            print(f"  {name}: {error}")
            mistakes[name] = {f: (None, right[f]) for f in FIELDS}
            continue
        wrong = {f: (got[f], right[f]) for f in FIELDS if not same(f, got[f], right[f])}
        print(f"  {name}: " + ("all correct" if not wrong else
              "; ".join(f"{f} was {g!r}, should be {r!r}" for f, (g, r) in wrong.items())))
        if wrong:
            mistakes[name] = wrong
    return mistakes


def main():
    truth = json.loads((HERE / "samples" / "truth.json").read_text(encoding="utf-8"))
    print(f"Reading {len(truth)} sample bills with {MODEL}")
    try:
        client = make_client()
        mistakes = score(truth, lambda name: read_bill(
            client, prepare_image((HERE / "samples" / name).read_bytes())))
    except AIError as error:
        sys.exit(f"Stopped early, so there is no score: {error}")
    print()
    for field in FIELDS:
        right = len(truth) - sum(field in wrong for wrong in mistakes.values())
        print(f"  {field:<10} {right}/{len(truth)}")
    (HERE / "results.json").write_text(json.dumps(
        {"model": MODEL, "bills": len(truth), "mistakes": mistakes}, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
