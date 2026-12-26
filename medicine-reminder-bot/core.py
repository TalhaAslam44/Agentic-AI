"""Storage and reminder rules. No WhatsApp code here, so it is easy to test.

All moments are stored as Unix seconds. Everything the bot must remember is in
SQLite, so a restart never loses a reminder or an alert.
"""

import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta

DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
LOOKBACK = 24 * 3600  # after downtime, doses this old are still reported
MAX_POSTPONE = 2 * 3600  # "Later" can delay the family alert at most this long
FREE_WINDOW = 24 * 3600 - 600  # WhatsApp allows normal messages for 24 hours; keep a safe margin
RETRY = 60  # wait this long after a failed send
BOT_SILENT = 3 * 60  # no sign of life for this long means something is wrong

ADVICE = (
    "Please do not take a double dose. For a missed dose, follow your "
    "doctor's or pharmacist's instructions."
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS people (
    phone TEXT NOT NULL, role TEXT NOT NULL, name TEXT NOT NULL,
    joined_at INTEGER NOT NULL, PRIMARY KEY (phone, role));
CREATE TABLE IF NOT EXISTS medicines (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, dose TEXT NOT NULL,
    times TEXT NOT NULL, days TEXT NOT NULL, end_date TEXT,
    paused INTEGER NOT NULL DEFAULT 0, deleted INTEGER NOT NULL DEFAULT 0,
    active_from INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS doses (
    id INTEGER PRIMARY KEY AUTOINCREMENT, med_id INTEGER NOT NULL,
    due_at INTEGER NOT NULL, name TEXT NOT NULL, dose TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending', reminders INTEGER NOT NULL DEFAULT 0,
    next_at INTEGER NOT NULL, alert_at INTEGER NOT NULL,
    answered_at INTEGER, UNIQUE (med_id, due_at));
CREATE TABLE IF NOT EXISTS outbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT, phone TEXT NOT NULL, content TEXT NOT NULL,
    created_at INTEGER NOT NULL, next_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS sent (
    wamid TEXT PRIMARY KEY, phone TEXT, dose_id INTEGER, status TEXT NOT NULL,
    error TEXT, at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS contacts (phone TEXT PRIMARY KEY, last_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS received (id TEXT PRIMARY KEY, at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS health (what TEXT PRIMARY KEY, at INTEGER NOT NULL, note TEXT);
"""


# ---------- reading what people type ----------

def parse_times(text):
    """'8:00 AM, 9pm' or '08:00 21:00' -> ['08:00', '21:00']"""
    found = []
    pattern = r"(\d{1,2})(?::(\d{2}))?\s*([ap]\.?m\.?)?"
    for part in re.split(r"\s*(?:,|;|\band\b|\n)\s*", text.strip().lower()):
        if not part:
            continue
        match = re.fullmatch(pattern, part)
        if not match or (match[2] is None and match[3] is None):
            raise ValueError("Please write times like: 8:00 AM, 9:00 PM")
        hour, minute = int(match[1]), int(match[2] or 0)
        if match[3]:
            if not 1 <= hour <= 12:
                raise ValueError("With AM or PM, the hour must be from 1 to 12.")
            hour = hour % 12 + (12 if match[3].startswith("p") else 0)
        if hour > 23 or minute > 59:
            raise ValueError("That is not a valid time. Example: 8:00 AM, 9:00 PM")
        found.append(f"{hour:02d}:{minute:02d}")
    if not found:
        raise ValueError("Please write at least one time, like: 8:00 AM")
    return sorted(set(found))


def parse_days(text):
    """'every day' or 'mon, wed, fri' -> '0123456' or '024'"""
    text = text.strip().lower()
    if text in ("daily", "every day", "everyday", "all"):
        return "0123456"
    days = set()
    for word in re.findall(r"[^\s,;]+", text):
        if word == "and":
            continue
        full = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
        hits = [i for i, name in enumerate(full) if len(word) >= 3 and name.startswith(word)]
        if not hits:
            raise ValueError("Please write: daily, or days like: Mon, Wed, Fri")
        days.add(hits[0])
    if not days:
        raise ValueError("Please write: daily, or days like: Mon, Wed, Fri")
    return "".join(str(d) for d in sorted(days))


def parse_end(text, today):
    """'none', '7 days' (today is day 1) or '2027-01-31' -> ISO date or None"""
    text = text.strip().lower()
    if text in ("none", "no", "never", "-"):
        return None
    match = re.fullmatch(r"(\d{1,4})\s*days?", text)
    if match and int(match[1]) > 0:
        return (today + timedelta(days=int(match[1]) - 1)).isoformat()
    try:
        end = date.fromisoformat(text)
    except ValueError:
        raise ValueError("Please write: none, 7 days, or a date like 2027-01-31") from None
    if end < today:
        raise ValueError("That date has already passed.")
    return end.isoformat()


def parse_text(text):
    text = " ".join(text.split())
    if not 1 <= len(text) <= 100:
        raise ValueError("Please write between 1 and 100 characters.")
    return text


def parse_phone(text, country_code):
    """'0300 1234567' or '+92 300 1234567' -> '923001234567'"""
    text = text.strip()
    digits = re.sub(r"\D", "", text)
    if re.search(r"[^\d\s()+.-]", text):
        raise ValueError("Please write only the phone number, like +92 300 1234567")
    if text.startswith("+"):
        pass
    elif digits.startswith("00"):
        digits = digits[2:]
    elif digits.startswith("0"):
        digits = country_code + digits[1:]
    elif not digits.startswith(country_code):
        raise ValueError(f"Please include the country code, like +{country_code} 300 1234567")
    wrong_length = digits.startswith("92") and len(digits) != 12  # Pakistan: 92 and 10 more digits
    if wrong_length or not 10 <= len(digits) <= 15 or digits.startswith("0"):
        raise ValueError(f"That number doesn't look complete. Example: +{country_code} 300 1234567")
    return digits


def show_time(hhmm):
    return time.fromisoformat(hhmm).strftime("%I:%M %p").lstrip("0")


def show_days(days):
    return "every day" if len(days) == 7 else ", ".join(DAY_NAMES[int(d)] for d in days)


# ---------- the store ----------

class Store:
    def __init__(self, path, tz, repeat_minutes=15, alert_minutes=45):
        self.tz = tz
        self.repeat = repeat_minutes * 60
        self.alert_after = alert_minutes * 60
        # The timer, the webhook and the dashboard share this file, each with its own connection.
        self.db = sqlite3.connect(path, timeout=15, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def close(self):
        self.db.close()

    @contextmanager
    def write(self):
        """One all-or-nothing change. Nobody else can write between its reads and writes."""
        if self.db.in_transaction:
            yield
            return
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self.db.rollback()
            raise
        self.db.commit()

    def _all(self, sql, *args):
        return self.db.execute(sql, args).fetchall()

    def _one(self, sql, *args):
        return self.db.execute(sql, args).fetchone()

    def clock(self, moment):
        return datetime.fromtimestamp(moment, self.tz).strftime("%I:%M %p").lstrip("0")

    def when(self, moment):
        return self.clock(moment) + datetime.fromtimestamp(moment, self.tz).strftime(", %a %d %b")

    def today(self, now):
        return datetime.fromtimestamp(now, self.tz).date()

    def _day_start(self, day):
        return int(datetime.combine(day, time(), self.tz).timestamp())

    # people

    def people(self, role=None):
        if role:
            return self._all("SELECT * FROM people WHERE role=? ORDER BY joined_at", role)
        return self._all("SELECT * FROM people ORDER BY role, joined_at")

    def parent(self):
        return self._one("SELECT * FROM people WHERE role='parent'")

    def add_person(self, phone, role, name, now):
        if role not in ("parent", "family"):
            raise ValueError("Please choose parent or family.")
        with self.write():
            if role == "parent" and self.parent():
                raise ValueError("A parent is already added. Remove them first.")
            if self._one("SELECT 1 FROM people WHERE phone=? AND role=?", phone, role):
                raise ValueError("This number is already added.")
            self.db.execute("INSERT INTO people VALUES (?,?,?,?)", (phone, role, name, now))

    def remove_person(self, phone, role):
        with self.write():
            gone = self.db.execute("DELETE FROM people WHERE phone=? AND role=?", (phone, role)).rowcount
            if gone and role == "parent":
                self.db.execute("UPDATE doses SET status='cancelled' WHERE status='pending'")
            if not self._one("SELECT 1 FROM people WHERE phone=?", phone):
                self.db.execute("DELETE FROM outbox WHERE phone=?", (phone,))
                self.db.execute("DELETE FROM contacts WHERE phone=?", (phone,))
        return bool(gone)

    # medicines

    def medicines(self):
        return self._all("SELECT * FROM medicines WHERE deleted=0 ORDER BY id")

    def medicine(self, med_id):
        return self._one("SELECT * FROM medicines WHERE id=? AND deleted=0", med_id)

    def add_medicine(self, name, dose, times, days, end_date, now):
        with self.write():
            return self.db.execute(
                "INSERT INTO medicines (name,dose,times,days,end_date,active_from) VALUES (?,?,?,?,?,?)",
                (name, dose, ",".join(times), days, end_date, now)).lastrowid

    def edit_medicine(self, med_id, field, value, now):
        if field not in ("name", "dose", "times", "days", "end_date"):
            raise ValueError("Unknown field")
        self.create_due_doses(now)  # keep doses already due under the old schedule
        if field == "times":
            value = ",".join(value)
        with self.write():
            self.db.execute(f"UPDATE medicines SET {field}=?, active_from=? WHERE id=?", (value, now, med_id))
            if field in ("name", "dose"):
                self.db.execute(f"UPDATE doses SET {field}=? WHERE med_id=? AND status='pending'",
                                (value, med_id))

    def set_paused(self, med_id, paused, now):
        with self.write():
            self.db.execute("UPDATE medicines SET paused=?, active_from=? WHERE id=?",
                            (int(paused), now, med_id))
            if paused:
                self._cancel_pending(med_id)

    def delete_medicine(self, med_id):
        with self.write():
            self.db.execute("UPDATE medicines SET deleted=1 WHERE id=?", (med_id,))
            self._cancel_pending(med_id)

    def _cancel_pending(self, med_id):
        self.db.execute("UPDATE doses SET status='cancelled' WHERE med_id=? AND status='pending'", (med_id,))

    # doses

    def schedule(self, med, day):
        """Due moments of one medicine on one local day."""
        if med["paused"] or str(day.weekday()) not in med["days"]:
            return []
        if med["end_date"] and day.isoformat() > med["end_date"]:
            return []
        return [int(datetime.combine(day, time.fromisoformat(t), self.tz).timestamp())
                for t in med["times"].split(",")]

    def create_due_doses(self, now):
        parent = self.parent()
        if not parent:
            return
        today = self.today(now)
        with self.write():
            for med in self.medicines():
                earliest = max(now - LOOKBACK, med["active_from"], parent["joined_at"])
                for day in (today - timedelta(days=1), today):
                    for due in self.schedule(med, day):
                        if earliest <= due <= now:
                            self.db.execute(
                                "INSERT OR IGNORE INTO doses (med_id,due_at,name,dose,next_at,alert_at) "
                                "VALUES (?,?,?,?,?,?)",
                                (med["id"], due, med["name"], med["dose"], due, due + self.alert_after))

    def tick(self, now):
        """Create new doses, queue alerts for missed ones, return doses to remind about."""
        self.create_due_doses(now)
        with self.write():
            for dose in self._all("SELECT * FROM doses WHERE status='pending' AND alert_at<=?", now):
                changed = self.db.execute("UPDATE doses SET status='missed' WHERE id=? AND status='pending'",
                                          (dose["id"],)).rowcount
                if not changed:
                    continue  # just paused or deleted from the dashboard
                if not dose["reminders"]:
                    status = "The reminder could not be sent. The bot or its internet may have been off."
                elif self._one("SELECT 1 FROM sent WHERE dose_id=? AND status IN ('delivered','read')", dose["id"]):
                    status = "Not confirmed."
                else:
                    status = "Not confirmed. The reminder may not have reached the phone. It may be off or offline."
                self._alert_family(dose, status, now)
        return self._all("SELECT * FROM doses WHERE status='pending' AND next_at<=? ORDER BY due_at,id", now)

    def dose(self, dose_id):
        return self._one("SELECT * FROM doses WHERE id=?", dose_id)

    def reminder_sent(self, dose_id, wamid, phone, now):
        with self.write():
            self.db.execute(
                "UPDATE doses SET reminders=reminders+1, next_at=?, "
                "alert_at=CASE WHEN reminders=0 THEN MAX(alert_at,?) ELSE alert_at END "
                "WHERE id=?", (now + self.repeat, now + self.repeat, dose_id))
            self.message_sent(wamid, phone, now, dose_id)

    def reminder_failed(self, dose_id, now):
        """Try again in a minute. The family alert still goes out on time."""
        with self.write():
            self.db.execute("UPDATE doses SET next_at=? WHERE id=?", (now + RETRY, dose_id))

    def answer(self, dose_id, action, at, now=None):
        """Record a button tapped at `at`. Returns (reply text, show a Taken button?)."""
        now = now or at
        with self.write():
            dose = self.dose(dose_id)
            if not dose or dose["status"] == "cancelled":
                return "This reminder is no longer active.", False
            what = f"{dose['name']} ({dose['dose']}), due {self.when(dose['due_at'])}"
            status = dose["status"]
            if status == "taken":
                return f"✅ Already recorded as taken at {self.when(dose['answered_at'])}: {what}", False
            if action == "taken":
                self.db.execute("UPDATE doses SET status='taken', answered_at=? WHERE id=?", (at, dose_id))
                if status in ("missed", "skipped"):
                    self._notify_family("medicine_confirmed_late", [
                        self._parent_name(), f"{dose['name']} ({dose['dose']})", self.when(dose["due_at"]),
                        self.when(at)], now)
                return f"✅ Taken at {self.clock(at)}: {what}", False
            if status == "skipped":
                return f"❌ Already recorded as skipped: {what}", True
            if action == "skip":
                self.db.execute("UPDATE doses SET status='skipped', answered_at=? WHERE id=?", (at, dose_id))
                if status != "missed":
                    self._alert_family(dose, "Skip was tapped.", now)
                return f"❌ Skipped: {what}\nYour family is being told. {ADVICE}", True
            if action == "later":
                if status == "missed":
                    return (f"Your family is already being told about {what}. If you take it, tap Taken.\n{ADVICE}",
                            True)
                limit = max(dose["alert_at"], dose["due_at"] + MAX_POSTPONE)
                next_at = at + self.repeat
                alert_at = min(max(dose["alert_at"], next_at + self.repeat), limit)
                self.db.execute("UPDATE doses SET next_at=?, alert_at=? WHERE id=?", (next_at, alert_at, dose_id))
                if next_at >= alert_at:
                    return f"⏰ {what}\nThis can't be postponed further. Please tap Taken or Skip.", True
                return f"⏰ OK, I'll remind you at {self.clock(next_at)}: {what}", False
            raise ValueError("Unknown action")

    def receive(self, message_id, phone, replied_to, payload, at, now):
        """Handle one incoming WhatsApp message exactly once.

        WhatsApp can leave out the phone number of people who use a username. Then the
        message they replied to tells us who they are.
        """
        with self.write():
            if self.db.execute("INSERT OR IGNORE INTO received VALUES (?,?)", (message_id, now)).rowcount == 0:
                return
            original = self._one("SELECT phone, dose_id FROM sent WHERE wamid=?", replied_to)
            if not phone and original:
                phone = original["phone"]
            roles = {row["role"] for row in self._all("SELECT role FROM people WHERE phone=?", phone)}
            if roles:
                self.db.execute("INSERT INTO contacts VALUES (?,?) ON CONFLICT(phone) DO UPDATE SET "
                                "last_at=MAX(last_at, excluded.last_at)", (phone, min(at, now)))
            tap = re.fullmatch(r"(taken|later|skip):(\d{1,15})", payload or "")
            action, dose_id = (tap[1], int(tap[2])) if tap else (None, None)
            if not tap and original and original["dose_id"] and (payload or "").lower() in ("taken", "later", "skip"):
                action, dose_id = payload.lower(), original["dose_id"]  # only the button's label was sent
            if "parent" in roles and action:
                text, button = self.answer(dose_id, action, min(at, now), now)
                self._queue(phone, {"text": text, "taken": dose_id if button else None}, now)
            elif "parent" in roles:
                self._queue(phone, {"text": "Please answer with the buttons under the medicine reminder: "
                                            "Taken, Later or Skip.", "taken": None}, now)
            elif "family" in roles:
                self._queue(phone, {"text": "Medicine alerts will arrive here. Use the dashboard to manage "
                                            "medicines.", "taken": None}, now)

    # health and the dashboard

    def seen(self, what, now, note=None):
        """Remember when something last happened: timer, whatsapp, webhook, sent or problem."""
        with self.write():
            self.db.execute("INSERT OR REPLACE INTO health VALUES (?,?,?)", (what, now, note))

    def bot_health(self, now):
        at = {row["what"]: row["at"] for row in self._all("SELECT * FROM health")}
        if "timer" not in at:
            return {"ok": False, "label": "Not started", "note": "Start it with bot.py"}
        if now - at["timer"] > BOT_SILENT:
            when = datetime.fromtimestamp(at["timer"], self.tz).strftime("%d %b, ") + self.clock(at["timer"])
            return {"ok": False, "label": "Stopped", "note": f"Last seen {when}"}
        if now - at.get("whatsapp", 0) > BOT_SILENT:
            return {"ok": False, "label": "No connection", "note": "Running, but WhatsApp doesn't accept it"}
        return {"ok": True, "label": "Working", "note": "Connected to WhatsApp"}

    def connection_notices(self, now):
        health = {row["what"]: row for row in self._all("SELECT * FROM health")}
        notices, problem = [], health.get("problem")
        if problem and now - problem["at"] < 3600:
            notices.append(f"Latest WhatsApp problem ({self.clock(problem['at'])}): {problem['note']}")
        # WhatsApp reports on every message within seconds. Silence means taps are lost too.
        first = self._one("SELECT MIN(at) AS at FROM sent WHERE at>?",
                          health["webhook"]["at"] if "webhook" in health else 0)["at"]
        if first and now - first > 600:
            notices.append("Button taps may not be reaching the bot. Check the webhook address (see README.md).")
        failed = self._one("SELECT COUNT(*) AS n, MAX(error) AS error FROM sent WHERE status='failed' AND at>?",
                           now - 24 * 3600)
        if failed["n"]:
            notices.append(f"WhatsApp could not deliver {failed['n']} message(s) in the last 24 hours: "
                           f"{failed['error']}")
        return notices

    def medicine_form(self, med):
        """A medicine as people read and type it."""
        return {"id": med["id"], "name": med["name"], "dose": med["dose"],
                "times": ", ".join(show_time(t) for t in med["times"].split(",")),
                "days": show_days(med["days"]), "end_date": med["end_date"] or "", "paused": bool(med["paused"])}

    def overview(self, now):
        """Everything the dashboard shows. Only reads, never creates doses."""
        today, parent = self.today(now), self.parent()
        days = [today - timedelta(days=back) for back in range(6, -1, -1)]
        found = {}
        for row in self._all("SELECT * FROM doses WHERE due_at>=?", self._day_start(days[0])):
            found[row["med_id"], row["due_at"]] = {
                "status": row["status"], "name": row["name"], "dose": row["dose"],
                "answered": self.clock(row["answered_at"]) if row["answered_at"] else None}
        for med in self.medicines():
            for day in days:
                for due in self.schedule(med, day):
                    if (med["id"], due) in found:
                        continue
                    if due > now - 60:
                        status = "upcoming"
                    elif parent and due >= max(med["active_from"], parent["joined_at"]):
                        status = "unsent"  # it was due, but the bot never handled it
                    else:
                        continue
                    found[med["id"], due] = {"status": status, "name": med["name"], "dose": med["dose"],
                                             "answered": None}

        names = {row["id"]: row["name"] for row in self._all("SELECT id, name FROM medicines")}
        totals = dict.fromkeys(("taken", "missed", "skipped", "unsent", "pending", "upcoming"), 0)
        todays, week = [], {}
        for (med_id, due), item in sorted(found.items(), key=lambda pair: pair[0][1]):
            if item["status"] == "cancelled":
                continue
            item["time"] = self.clock(due)
            totals[item["status"]] += 1
            day = self.today(due)
            if day == today:
                todays.append(item)
            if day in days:
                cells = week.setdefault(med_id, {"name": names[med_id], "cells": [[] for _ in days]})["cells"]
                cells[days.index(day)].append({"status": item["status"], "time": item["time"]})

        bot, notices = self.bot_health(now), []
        waiting = len(self.outbox())
        if not bot["ok"]:
            notices.append({"serious": True, "text": f"Reminders are not being sent. Bot: {bot['label'].lower()}. "
                                                     f"{bot['note']}."})
        if waiting:
            notices.append({"serious": True, "text": f"Messages still waiting to be sent: {waiting}."})
        notices += [{"serious": True, "text": text} for text in self.connection_notices(now)]
        for item in todays:
            if item["status"] in ("missed", "unsent", "skipped"):
                reason = {"missed": "was not confirmed", "unsent": "had no reminder sent",
                          "skipped": "was skipped"}[item["status"]]
                notices.append({"serious": True, "text": f"{item['time']} {item['name']} {reason}. "
                                                         f"Please call and check. {ADVICE}"})
        if not parent:
            notices.append({"serious": False, "text": "No parent is added yet, so no reminders are sent."})
        if not self.people("family"):
            notices.append({"serious": True, "text": "No family member is added, so nobody gets alerts."})
        return {"clock": self.clock(now), "timezone": str(self.tz), "bot": bot, "notices": notices,
                "parent": parent["name"] if parent else None, "family": len(self.people("family")),
                "people": [{"phone": p["phone"], "role": p["role"], "name": p["name"]} for p in self.people()],
                "totals": totals, "today": todays, "days": [d.strftime("%a %d") for d in days],
                "week": list(week.values()), "medicines": [self.medicine_form(m) for m in self.medicines()]}

    # messages waiting to be delivered

    def _parent_name(self):
        parent = self.parent()
        return parent["name"] if parent else "Your parent"

    def _queue(self, phone, content, now):
        self.db.execute("INSERT INTO outbox (phone,content,created_at,next_at) VALUES (?,?,?,?)",
                        (phone, json.dumps(content), now, now))

    def _notify_family(self, template, params, now):
        for person in self.people("family"):
            self._queue(person["phone"], {"template": template, "params": params}, now)

    def _alert_family(self, dose, status, now):
        self._notify_family("medicine_alert", [self._parent_name(), f"{dose['name']} ({dose['dose']})",
                                               self.when(dose["due_at"]), status], now)

    def can_chat(self, phone, now):
        """Did this person write or tap recently enough to get a normal, free message?"""
        row = self._one("SELECT last_at FROM contacts WHERE phone=?", phone)
        return bool(row) and now - row["last_at"] < FREE_WINDOW

    def outbox(self, now=None):
        """All waiting messages, or only those due for a try."""
        if now is None:
            return self._all("SELECT * FROM outbox ORDER BY id")
        return self._all("SELECT * FROM outbox WHERE next_at<=? ORDER BY id", now)

    def outbox_done(self, item_id):
        with self.write():
            self.db.execute("DELETE FROM outbox WHERE id=?", (item_id,))

    def outbox_retry(self, item_id, now):
        with self.write():
            self.db.execute("UPDATE outbox SET next_at=? WHERE id=?", (now + RETRY, item_id))

    def message_sent(self, wamid, phone, now, dose_id=None):
        with self.write():  # a delivery report can arrive before this line runs
            self.db.execute("INSERT INTO sent VALUES (?,?,?,'sent',NULL,?) ON CONFLICT(wamid) DO UPDATE SET "
                            "phone=excluded.phone, dose_id=excluded.dose_id", (wamid, phone, dose_id, now))

    def delivery_report(self, wamid, status, error, now):
        """Reports can arrive out of order, so a message never moves backwards."""
        order = {"sent": 0, "failed": 1, "delivered": 2, "read": 3}
        if status not in order:
            return
        with self.write():
            old = self._one("SELECT status FROM sent WHERE wamid=?", wamid)
            if not old:
                self.db.execute("INSERT INTO sent VALUES (?,NULL,NULL,?,?,?)", (wamid, status, error, now))
            elif order[status] > order[old["status"]]:
                self.db.execute("UPDATE sent SET status=?, error=? WHERE wamid=?", (status, error, wamid))

    def clean_up(self, now):
        """Forget technical records after 30 days. Dose history is kept."""
        with self.write():
            for table in ("sent", "received"):
                self.db.execute(f"DELETE FROM {table} WHERE at<?", (now - 30 * 24 * 3600,))
