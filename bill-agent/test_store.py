"""Tests for storage, sums and tools. No internet or key needed."""

import tempfile
import unittest
from datetime import date
from pathlib import Path

from store import BillError, Store, parse_amount
from tools import DECLARATIONS, run_tool

TODAY = date(2026, 12, 26)


def bill(**changes):
    return {"company": "Sample Electric", "category": "electricity", "amount": "4560.50",
            "currency": "PKR", "bill_date": "2026-12-05", "due_date": "2026-12-28"} | changes


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Store(Path(folder.name) / "bills.db", today=lambda: TODAY)

    def save(self, paid=False, **changes):
        bill_id = self.store.add_draft(bill(**changes))
        self.store.approve(bill_id, bill(**changes))
        if paid:
            self.store.set_paid(bill_id, True)
        return bill_id


class StoreTests(Base):
    def test_amounts_are_exact(self):
        self.assertEqual(parse_amount("4,560.50"), 456050)
        self.assertEqual(parse_amount(0.29), 29)
        for bad in ("", "abc", "0", "-5", "1.005", "NaN", "Infinity"):
            with self.subTest(bad), self.assertRaises(BillError):
                parse_amount(bad)

    def test_many_small_amounts_add_up_exactly(self):
        for _ in range(10):
            self.save(amount="0.10")
        self.assertEqual(self.store.totals()[0]["total"], "1.00")

    def test_draft_is_invisible_until_approved(self):
        bill_id = self.store.add_draft(bill())
        self.assertEqual(self.store.search()["matching"], 0)
        self.assertEqual(self.store.totals(), [])
        self.assertEqual(self.store.due(), [])
        self.store.approve(bill_id, bill(amount="4000"))
        self.assertEqual(self.store.search()["bills"][0]["amount"], "4000.00")
        self.assertEqual(self.store.drafts(), [])

    def test_approval_needs_the_important_fields(self):
        bill_id = self.store.add_draft({"company": "", "amount": None})
        for missing in ("company", "amount", "bill_date"):
            with self.subTest(missing), self.assertRaises(BillError):
                self.store.approve(bill_id, bill(**{missing: None}))

    def test_cannot_approve_twice(self):
        bill_id = self.save()
        with self.assertRaises(BillError):
            self.store.approve(bill_id, bill(amount="1"))

    def test_duplicate_is_flagged(self):
        saved = self.save()
        self.store.add_draft(bill(company="SAMPLE ELECTRIC"))
        self.assertEqual(self.store.drafts()[0]["duplicate_of"], saved)

    def test_currencies_are_never_mixed(self):
        self.save()
        self.save(currency="USD", amount="10")
        self.assertEqual([(t["currency"], t["total"]) for t in self.store.totals()],
                         [("PKR", "4560.50"), ("USD", "10.00")])

    def test_due_includes_overdue_but_not_paid_or_later(self):
        overdue = self.save(due_date="2026-12-20")
        today = self.save(due_date="2026-12-26")
        last = self.save(due_date="2027-01-02")
        self.save(due_date="2027-01-03")
        self.save(due_date="2026-12-27", paid=True)
        self.save(due_date=None)
        self.assertEqual([b["id"] for b in self.store.due(7)], [overdue, today, last])
        self.assertEqual([b["state"] for b in self.store.due(7)], ["overdue", "due", "due"])

    def test_filters(self):
        self.save(bill_date="2026-01-31")
        self.save(bill_date="2026-02-01", paid=True)
        self.save(company="100% Fresh", category="groceries")
        self.assertEqual(self.store.search(date_to="2026-01-31")["matching"], 1)
        self.assertEqual(self.store.search(paid=True)["matching"], 1)
        self.assertEqual(self.store.search(text="%")["matching"], 1)
        self.assertEqual(self.store.search(text="FRESH", category="groceries")["matching"], 1)

    def test_group_by_month(self):
        self.save(bill_date="2026-11-05")
        self.save(paid=True)
        months = self.store.totals(group_by="month")
        self.assertEqual([(m["month"], m["still_unpaid"]) for m in months],
                         [("2026-11", "4560.50"), ("2026-12", "0.00")])


class ToolTests(Base):
    def test_no_tool_can_approve_delete_or_pay(self):
        self.assertEqual({d["name"] for d in DECLARATIONS},
                         {"search_bills", "total_spent", "bills_due", "propose_bill"})

    def test_mistakes_come_back_as_errors(self):
        for name, args in (("delete_bill", {"id": 1}), ("search_bills", {"sql": "x"}),
                           ("total_spent", {"date_from": "last week"}),
                           ("total_spent", {"group_by": "year"}), ("bills_due", {"days": -1}),
                           ("propose_bill", {"company": "A", "category": "other", "amount": "lots"})):
            with self.subTest(name=name, args=args):
                self.assertIn("error", run_tool(self.store, name, args))

    def test_proposal_stays_a_draft(self):
        result = run_tool(self.store, "propose_bill",
                          {"company": "Shop", "category": "groceries", "amount": "250"})
        self.assertIn("proposal_id", result)
        self.assertEqual(self.store.search()["matching"], 0)
        self.assertEqual(self.store.drafts()[0]["bill_date"], "2026-12-26")

    def test_whole_number_sent_as_float(self):
        self.assertEqual(run_tool(self.store, "bills_due", {"days": 7.0}),
                         {"due_soon": [], "already_overdue": []})

    def test_overdue_and_due_soon_are_separate(self):
        late, soon = self.save(due_date="2026-12-20"), self.save()
        result = run_tool(self.store, "bills_due", {})
        self.assertEqual([b["id"] for b in result["due_soon"]], [soon])
        self.assertEqual([b["id"] for b in result["already_overdue"]], [late])


if __name__ == "__main__":
    unittest.main()
