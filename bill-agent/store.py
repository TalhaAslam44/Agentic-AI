"""Bill storage and all the arithmetic.

Money is stored as whole minor units (paisa, cents), never as floats, so
totals are exact. A bill is a "draft" until a person approves it. Search,
totals and due lists only ever see approved bills.
"""

import sqlite3
from contextlib import contextmanager
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

CATEGORIES = ("electricity", "gas", "water", "internet", "phone", "rent",
              "groceries", "food", "transport", "health", "education",
              "shopping", "other")

SCHEMA = """
CREATE TABLE IF NOT EXISTS bills (
    id           INTEGER PRIMARY KEY,
    status       TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'approved')),
    company      TEXT NOT NULL,
    category     TEXT NOT NULL,
    amount_minor INTEGER,
    currency     TEXT NOT NULL,
    bill_date    TEXT,
    due_date     TEXT,
    paid_on      TEXT,
    note         TEXT NOT NULL DEFAULT '',
    image        TEXT
)
"""


class BillError(ValueError):
    """A problem worth showing to the user or the AI as it is."""


def parse_amount(value):
    """'Rs 4,560.50' style text or a number -> 456050."""
    text = str(value).replace(",", "").strip()
    try:
        amount = Decimal(text)
    except InvalidOperation:
        raise BillError(f"'{value}' is not an amount") from None
    if not amount.is_finite() or amount <= 0 or amount > 1_000_000_000:
        raise BillError("The amount must be more than 0 and at most 1,000,000,000")
    minor = amount * 100
    if minor != int(minor):
        raise BillError("The amount can have at most 2 decimal places")
    return int(minor)


def format_amount(minor):
    return f"{Decimal(minor) / 100:.2f}"


def parse_date(value, name="date"):
    if value is None or value == "":
        return None
    try:
        return date.fromisoformat(str(value)).isoformat()
    except ValueError:
        raise BillError(f"The {name} must look like 2026-12-31, not '{value}'") from None


def clean(fields, draft):
    """Check a bill's fields. A draft may still miss its amount and bill date."""
    company = str(fields.get("company") or "").strip()[:120]
    category = str(fields.get("category") or "other").strip().lower()
    currency = str(fields.get("currency") or "PKR").strip().upper()
    if not company and not draft:
        raise BillError("The company name is missing")
    if category not in CATEGORIES:
        raise BillError(f"The category must be one of: {', '.join(CATEGORIES)}")
    if not (len(currency) == 3 and currency.isascii() and currency.isalpha()):
        raise BillError("The currency must be a 3-letter code such as PKR")
    amount = fields.get("amount")
    row = {
        "company": company,
        "category": category,
        "currency": currency,
        "amount_minor": None if amount in (None, "") else parse_amount(amount),
        "bill_date": parse_date(fields.get("bill_date"), "bill date"),
        "due_date": parse_date(fields.get("due_date"), "due date"),
        "note": str(fields.get("note") or "").strip()[:300],
    }
    if not draft:
        if row["amount_minor"] is None:
            raise BillError("The amount is missing")
        if row["bill_date"] is None:
            raise BillError("The bill date is missing")
    return row


class Store:
    def __init__(self, path, today=date.today):
        self.path = str(path)
        self.today = today
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.execute(SCHEMA)

    @contextmanager
    def _db(self):
        # One short connection per call keeps this safe across web threads.
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def _view(self, row):
        due, paid = row["due_date"], row["paid_on"]
        today = self.today()
        if paid:
            state = "paid"
        elif not due:
            state = "no due date"
        elif due < today.isoformat():
            state = "overdue"
        else:
            state = "due"
        return {
            "id": row["id"], "company": row["company"], "category": row["category"],
            "amount": None if row["amount_minor"] is None else format_amount(row["amount_minor"]),
            "currency": row["currency"], "bill_date": row["bill_date"],
            "due_date": due, "paid_on": paid, "state": state,
            "note": row["note"], "has_image": bool(row["image"]),
        }

    # -- drafts and approval -------------------------------------------------

    def add_draft(self, fields, image=None):
        row = clean(fields, draft=True) | {"image": image}
        with self._db() as db:
            cur = db.execute(
                f"INSERT INTO bills ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})",
                tuple(row.values()))
            return cur.lastrowid

    def drafts(self):
        with self._db() as db:
            rows = db.execute("SELECT * FROM bills WHERE status = 'draft' ORDER BY id").fetchall()
            return [self._view(r) | {"duplicate_of": self._duplicate(db, r)} for r in rows]

    def _duplicate(self, db, row):
        found = db.execute(
            "SELECT id FROM bills WHERE status = 'approved' AND lower(company) = lower(?)"
            " AND amount_minor = ? AND currency = ? AND bill_date = ?",
            (row["company"], row["amount_minor"], row["currency"], row["bill_date"])).fetchone()
        return found["id"] if found else None

    def approve(self, bill_id, fields):
        """Save the details a person checked. Only the web page calls this."""
        row = clean(fields, draft=False)
        paid_on = parse_date(fields.get("paid_on"), "paid date")
        with self._db() as db:
            changed = db.execute(
                f"UPDATE bills SET status = 'approved', paid_on = ?, "
                f"{', '.join(f'{k} = ?' for k in row)} WHERE id = ? AND status = 'draft'",
                (paid_on, *row.values(), bill_id)).rowcount
        if not changed:
            raise BillError("That bill is not waiting for approval")

    def set_paid(self, bill_id, paid):
        with self._db() as db:
            changed = db.execute(
                "UPDATE bills SET paid_on = ? WHERE id = ? AND status = 'approved'",
                (self.today().isoformat() if paid else None, bill_id)).rowcount
        if not changed:
            raise BillError("That bill was not found")

    def delete(self, bill_id):
        """Delete a bill and return its image name, if it had one."""
        with self._db() as db:
            row = db.execute("SELECT image FROM bills WHERE id = ?", (bill_id,)).fetchone()
            if not row:
                raise BillError("That bill was not found")
            db.execute("DELETE FROM bills WHERE id = ?", (bill_id,))
            return row["image"]

    def image(self, bill_id):
        with self._db() as db:
            row = db.execute("SELECT image FROM bills WHERE id = ?", (bill_id,)).fetchone()
            return row["image"] if row else None

    # -- questions -----------------------------------------------------------

    @staticmethod
    def _where(text=None, category=None, date_from=None, date_to=None, paid=None):
        sql, args = ["status = 'approved'"], []
        if text:
            # instr, not LIKE, so % and _ in a name are ordinary characters.
            sql.append("(instr(lower(company), lower(?)) OR instr(lower(note), lower(?)))")
            args += [text, text]
        if category:
            if category not in CATEGORIES:
                raise BillError(f"The category must be one of: {', '.join(CATEGORIES)}")
            sql.append("category = ?")
            args.append(category)
        start, end = parse_date(date_from, "start date"), parse_date(date_to, "end date")
        if start and end and start > end:
            raise BillError("The start date is after the end date")
        if start:
            sql.append("bill_date >= ?")
            args.append(start)
        if end:
            sql.append("bill_date <= ?")
            args.append(end)
        if paid is not None:
            sql.append("paid_on IS NOT NULL" if paid else "paid_on IS NULL")
        return " AND ".join(sql), args

    def search(self, limit=50, **filters):
        where, args = self._where(**filters)
        with self._db() as db:
            count = db.execute(f"SELECT count(*) FROM bills WHERE {where}", args).fetchone()[0]
            rows = db.execute(f"SELECT * FROM bills WHERE {where}"
                              " ORDER BY bill_date DESC, id DESC LIMIT ?", (*args, limit)).fetchall()
        return {"matching": count, "bills": [self._view(r) for r in rows]}

    def totals(self, group_by=None, **filters):
        """Totals per currency. Different currencies are never added together."""
        groups = {None: "''", "month": "substr(bill_date, 1, 7)",
                  "category": "category", "company": "company"}
        if group_by not in groups:
            raise BillError("group_by must be month, category or company")
        where, args = self._where(**filters)
        with self._db() as db:
            rows = db.execute(
                f"SELECT {groups[group_by]} AS grp, currency, count(*) AS n, sum(amount_minor) AS total,"
                " sum(CASE WHEN paid_on IS NULL THEN amount_minor ELSE 0 END) AS unpaid"
                f" FROM bills WHERE {where} GROUP BY grp, currency ORDER BY grp, currency",
                args).fetchall()
        result = []
        for r in rows:
            item = {"currency": r["currency"], "total": format_amount(r["total"]),
                    "still_unpaid": format_amount(r["unpaid"]), "bills": r["n"]}
            result.append({group_by: r["grp"], **item} if group_by else item)
        return result

    def due(self, days=7):
        """Unpaid bills that are overdue or due within `days` days."""
        if isinstance(days, bool) or not isinstance(days, int) or not 0 <= days <= 366:
            raise BillError("days must be a whole number from 0 to 366")
        until = (self.today() + timedelta(days=days)).isoformat()
        with self._db() as db:
            rows = db.execute(
                "SELECT * FROM bills WHERE status = 'approved' AND paid_on IS NULL"
                " AND due_date <= ? ORDER BY due_date, id", (until,)).fetchall()
        return [self._view(r) for r in rows]
