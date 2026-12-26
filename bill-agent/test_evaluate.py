"""Tests for the scoring, so a wrong answer cannot count as right."""

import contextlib
import io
import json
import unittest

from config import HERE
from evaluate import score
from store import BillError

TRUTH = json.loads((HERE / "samples" / "truth.json").read_text(encoding="utf-8"))


def run(read):
    with contextlib.redirect_stdout(io.StringIO()):
        return score(TRUTH, read, pause=0)


class ScoreTests(unittest.TestCase):
    def test_perfect_answers(self):
        self.assertEqual(run(lambda n: TRUTH[n] | {"company": TRUTH[n]["company"].upper()}), {})

    def test_mistakes_are_counted(self):
        mistakes = run(lambda n: TRUTH[n] | {"amount": "1.00", "due_date": None})
        self.assertEqual(len(mistakes), len(TRUTH))
        self.assertEqual(sum("due_date" in m for m in mistakes.values()),
                         sum(t["due_date"] is not None for t in TRUTH.values()))

    def test_refused_photo_counts_as_all_wrong(self):
        def refuse(name):
            raise BillError("not a bill")
        self.assertEqual({len(m) for m in run(refuse).values()}, {6})

    def test_every_sample_photo_exists(self):
        for name in TRUTH:
            self.assertTrue((HERE / "samples" / name).is_file(), name)


if __name__ == "__main__":
    unittest.main()
