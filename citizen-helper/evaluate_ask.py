"""Mark the Ask page on the 100 test questions.

  python evaluate_ask.py             ask every question that has no result yet
  python evaluate_ask.py --fresh     forget old results and ask all of them again (about 7 minutes)
  python evaluate_ask.py --search    only check the search. No AI, takes a second

Results are kept, so a run that hits the free limit can carry on later. They are
forgotten when the code or the data changes, so a score is never a mix of versions.
"""

import argparse
import hashlib
import json
import re
import sys
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ask import MODEL, AIError, Ask, DailyLimit
from safety import language, urgent_kind
from search import Search, plain, region_named

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"
PAUSE = 4.5  # seconds between questions: about 13 a minute, under the free limit


def grade(question, result):
    """Return what is wrong. An empty list is a pass."""
    kind = question["kind"]
    if result["kind"] != kind:
        return [f"expected {kind}, got {result['kind']}"]
    if kind != "answer":
        return []
    wrong = []
    ids = [s["id"] for s in result["sources"]]
    if question["sources"] and not set(ids) & set(question["sources"]):
        wrong.append(f"expected a source in {question['sources']}, got {ids}")
    text = plain(result["answer"])
    for need in question["must"]:
        # A number must stand alone, so that "5" is not found inside "15".
        options = [rf"(?<!\d){o}(?!\d)" if o.isdigit() else re.escape(plain(o)) for o in need.split("|")]
        if not re.search("|".join(options), text):
            wrong.append(f"missing: {need}")
    shown = set(question.get("not", [])) & {*result.get("offices", []), *result.get("helplines", [])}
    if shown:
        wrong.append(f"shows an office from another area: {', '.join(sorted(shown))}")
    if language(result["answer"]) != result["language"]:
        wrong.append("wrong language")
    return wrong


def fingerprint():
    """Changes whenever anything that affects an answer changes."""
    files = [HERE / f for f in ("ask.py", "safety.py", "search.py", "records.py")] + sorted((HERE / "data").glob("*.json"))
    return hashlib.sha256(MODEL.encode() + b"".join(f.read_bytes() for f in files)).hexdigest()[:12]


def check_search(questions):
    regions = {q["id"]: region_named(q["question"]) or q.get("area", "") for q in questions}
    search = {region: Search(region=region) for region in set(regions.values())}
    missed = [q["id"] for q in questions if q["kind"] == "answer" and q["sources"]
              and not {p.id for p in search[regions[q["id"]]].find(q["question"], 12)} & set(q["sources"])]
    urgent = [q["id"] for q in questions if bool(urgent_kind(q["question"])) != (q["kind"] == "urgent")]
    print(f"Right passage found: all but {missed or 'none'}. Urgent wrongly sorted: {urgent or 'none'}.")
    return missed + urgent


def ask_all(questions, done, save):
    ask = Ask()
    stop = threading.Event()

    def one(question):
        for _ in range(4):
            if stop.is_set():
                return None
            try:
                return ask.answer(question["question"], region=question.get("area", ""))
            except DailyLimit as error:
                if not stop.is_set():
                    stop.set()
                    print(error)
                return None
            except AIError as error:
                if "limit" not in str(error):
                    return {"kind": "error", "error": str(error)}
                time.sleep(25)
        return None  # still over the limit: leave it for the next run

    lock = threading.Lock()

    def keep(question):
        result = one(question)
        with lock:
            if result and result["kind"] != "error":
                done[question["id"]] = result
                save()

    with ThreadPoolExecutor(4) as pool:
        for q in questions:
            if q["id"] not in done and not stop.is_set():
                pool.submit(keep, q)
                if not urgent_kind(q["question"]):
                    time.sleep(PAUSE)


def report(questions, done):
    groups, failed = defaultdict(lambda: [0, 0]), []
    names = {"e": "English", "u": "Urdu", "r": "Roman Urdu"}
    for q in questions:
        if q["id"] not in done:
            continue
        wrong = grade(q, done[q["id"]])
        for group in (names.get(q["id"][0], "Other"), q["kind"], "TOTAL"):
            groups[group][0] += not wrong
            groups[group][1] += 1
        if wrong:
            failed.append(q["id"])
            print(f"\n{q['id']} {q['question']}\n   {'; '.join(wrong)}\n   {done[q['id']].get('answer', '')}")
    print()
    for name, (passed, total) in groups.items():
        print(f"{name:<11} {passed}/{total}")
    if len(done) < len(questions):
        print(f"{len(questions) - len(done)} questions not asked yet. Run this again later.")
    return failed


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--fresh", action="store_true")
    parser.add_argument("--search", action="store_true")
    parser.add_argument("--file", default="tests/questions.json")
    options = parser.parse_args()
    path = HERE / options.file
    questions = json.loads(path.read_text(encoding="utf-8"))
    if check_search(questions) and options.search:
        sys.exit(1)
    if options.search:
        return
    RESULTS.mkdir(exist_ok=True)
    store = RESULTS / f"{path.stem}-{fingerprint()}.json"
    done = json.loads(store.read_text(encoding="utf-8")) if store.exists() and not options.fresh else {}

    def save():
        store.write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")

    ask_all(questions, done, save)
    if report(questions, done) or len(done) < len(questions):
        sys.exit(1)


if __name__ == "__main__":
    main()
