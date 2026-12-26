"""Run with: python -m unittest -v   (uses a simulated WhatsApp and a fake clock)"""

import hashlib
import hmac
import http.client
import json
import logging
import os
import tempfile
import threading
import unittest
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock
from zoneinfo import ZoneInfo

import bot
import core
import dashboard
import setup_templates
from whatsapp import TEMPLATES, WhatsApp

logging.disable(logging.CRITICAL)
TZ = ZoneInfo("Asia/Karachi")
MIN = 60
FAMILY, PARENT, STRANGER = "923000000100", "923000000200", "923000000300"


def at(text):
    return int(datetime.fromisoformat(text).replace(tzinfo=TZ).timestamp())


EIGHT = at("2026-12-28 08:00")  # a Monday


class Parsing(unittest.TestCase):
    def test_times(self):
        self.assertEqual(core.parse_times("9pm, 8:00 AM"), ["08:00", "21:00"])
        self.assertEqual(core.parse_times("12 am and 12:30 pm"), ["00:00", "12:30"])
        for bad in ("8", "25:00", "13 pm", "8:75", "", "morning"):
            with self.assertRaises(ValueError, msg=bad):
                core.parse_times(bad)

    def test_days_and_end(self):
        self.assertEqual(core.parse_days("Mon, wednesday and Fri"), "024")
        self.assertEqual(core.parse_days("daily"), "0123456")
        with self.assertRaises(ValueError):
            core.parse_days("someday")
        today = date(2026, 12, 28)
        self.assertIsNone(core.parse_end("none", today))
        self.assertEqual(core.parse_end("7 days", today), "2027-01-03")
        with self.assertRaises(ValueError):
            core.parse_end("2026-12-27", today)


class Base:
    def make_store(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "test.db")
        self.store = core.Store(self.path, TZ)
        self.addCleanup(lambda: self.store.close())

    def connect(self, moment=EIGHT - 3600):
        self.store.add_person(FAMILY, "family", "Sara", moment)
        self.store.add_person(PARENT, "parent", "Dad", moment)

    def add(self, moment=EIGHT - 3600, days="0123456", end=None):
        return self.store.add_medicine("Tablet", "1 pill", ["08:00"], days, end, moment)

    def alerts(self, phone=FAMILY):
        return [m["content"] for m in self.store.outbox() if m["phone"] == phone]

    def serve(self, server):
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .02}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server


class Rules(Base, unittest.TestCase):
    def setUp(self):
        self.make_store()
        self.connect()
        self.med = self.add()

    def remind(self, moment):
        due = self.store.tick(moment)
        for dose in due:
            self.store.reminder_sent(dose["id"], f"w{dose['id']}-{moment}", PARENT, moment)
        return len(due)

    def test_reminds_three_times_then_alerts_once(self):
        sent = [m for m in range(-5, 121) if self.remind(EIGHT + m * MIN)]
        self.assertEqual(sent, [0, 15, 30])
        self.assertEqual(len(self.alerts()), 1)
        self.assertIn("Not confirmed", self.alerts()[0])
        self.assertIn("may not have reached", self.alerts()[0])

    def test_no_alert_before_45_minutes(self):
        self.remind(EIGHT)
        self.remind(EIGHT + 44 * MIN)
        self.assertEqual(self.alerts(), [])

    def test_taken_stops_everything_and_double_tap_is_safe(self):
        self.remind(EIGHT)
        self.store.answer(1, "taken", EIGHT + MIN)
        self.assertIn("Already", self.store.answer(1, "taken", EIGHT + 2 * MIN)[0])
        self.assertIn("Already", self.store.answer(1, "skip", EIGHT + 2 * MIN)[0])
        self.assertEqual(sum(self.remind(EIGHT + m * MIN) for m in range(3, 120)), 0)
        self.assertEqual(self.alerts(), [])

    def test_skip_alerts_immediately_and_once(self):
        self.remind(EIGHT)
        self.store.answer(1, "skip", EIGHT + MIN)
        self.store.answer(1, "skip", EIGHT + MIN)
        self.remind(EIGHT + 60 * MIN)
        self.assertEqual(len(self.alerts()), 1)

    def test_late_confirmation_updates_family(self):
        self.remind(EIGHT)
        self.remind(EIGHT + 45 * MIN)
        self.store.answer(1, "taken", EIGHT + 60 * MIN)
        self.assertEqual(len(self.alerts()), 2)
        self.assertIn("medicine_confirmed_late", self.alerts()[1])

    def test_later_delays_but_cannot_hide_a_missed_dose(self):
        self.remind(EIGHT)
        self.store.answer(1, "later", EIGHT + 40 * MIN)
        self.assertEqual(self.remind(EIGHT + 54 * MIN), 0)
        self.assertEqual(self.remind(EIGHT + 55 * MIN), 1)
        self.assertEqual(self.alerts(), [])
        for m in range(56, 121):
            self.remind(EIGHT + m * MIN)
            self.store.answer(1, "later", EIGHT + m * MIN)
        self.assertEqual(len(self.alerts()), 1)

    def test_restart_keeps_state(self):
        self.remind(EIGHT)
        self.store.close()
        self.store = core.Store(self.path, TZ)
        self.assertEqual(self.remind(EIGHT + 5 * MIN), 0)
        self.assertEqual(self.remind(EIGHT + 15 * MIN), 1)

    def test_short_downtime_still_reminds(self):
        self.assertEqual(self.remind(EIGHT + 40 * MIN), 1)
        self.remind(EIGHT + 46 * MIN)
        self.assertEqual(self.alerts(), [])  # parent gets 15 minutes to answer
        self.remind(EIGHT + 55 * MIN)
        self.assertEqual(len(self.alerts()), 1)

    def test_long_downtime_tells_family_not_parent(self):
        self.assertEqual(self.remind(EIGHT + 180 * MIN), 0)
        self.assertIn("could not be sent", self.alerts()[0])
        self.assertEqual(self.alerts(PARENT), [])

    def test_no_past_doses_after_add_edit_or_resume(self):
        noon = EIGHT + 240 * MIN
        self.remind(EIGHT)
        self.store.answer(1, "taken", EIGHT)
        self.add(noon)
        self.store.edit_medicine(self.med, "times", ["09:00"], noon)
        self.assertEqual(self.remind(noon), 0)
        self.assertEqual(self.alerts(), [])

    def test_pause_and_delete_stop_pending(self):
        for stop in (lambda: self.store.set_paused(self.med, True, EIGHT + MIN),
                     lambda: self.store.delete_medicine(self.med)):
            self.remind(EIGHT)
            stop()
            self.assertEqual(self.remind(EIGHT + 60 * MIN), 0)
        self.assertEqual(self.alerts(), [])

    def test_days_and_end_date(self):
        self.store.delete_medicine(self.med)
        self.add(days="02", end="2026-12-30")  # Mon, Wed; ends Wednesday
        day = 24 * 60 * MIN
        self.assertEqual([d for d in range(9) if self.remind(EIGHT + d * day)], [0, 2])

    def test_people(self):
        with self.assertRaises(ValueError):
            self.store.add_person(STRANGER, "parent", "X", EIGHT)
        self.store.add_person(PARENT, "family", "Dad", EIGHT)  # one phone can be both, for a trial
        self.store.remove_person(PARENT, "parent")
        self.assertEqual(self.remind(EIGHT), 0)

    def test_phone_numbers(self):
        for good in ("0300 0000100", "+92 300 0000100", "0092-300-0000100", "923000000100"):
            self.assertEqual(core.parse_phone(good, "92"), FAMILY)
        for bad in ("3000000100", "0300", "abc", "", "+92 300 0000100 x", "+92 300 000010", "0300 00001000"):
            with self.assertRaises(ValueError, msg=bad):
                core.parse_phone(bad, "92")

    def test_delivery_reports_in_any_order(self):
        self.store.delivery_report("a", "delivered", None, EIGHT)  # before we saved the message
        self.store.message_sent("a", PARENT, EIGHT, 1)
        self.store.delivery_report("a", "sent", None, EIGHT)
        row = self.store._one("SELECT * FROM sent")
        self.assertEqual((row["status"], row["dose_id"], row["phone"]), ("delivered", 1, PARENT))


class Dashboard(Base, unittest.TestCase):
    def setUp(self):
        self.make_store()
        self.connect()

        class TestHandler(dashboard.Handler):
            open_store = staticmethod(lambda: core.Store(self.path, TZ))
        self.server = self.serve(ThreadingHTTPServer(("127.0.0.1", 0), TestHandler))

    def ask(self, path="/api/state", data=None, **headers):
        link = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        self.addCleanup(link.close)
        link.request("POST" if data is not None else "GET", path,
                     json.dumps(data) if data is not None else None, headers)
        answer = link.getresponse()
        return answer.status, answer.read().decode()

    def send(self, **data):
        return self.ask("/api/change", data, **{"X-Medicine-Dashboard": "1"})

    def test_manage_medicines(self):
        form = {"name": "A <b>", "dose": "1 pill", "times": "8:00 AM, 9pm", "days": "Mon, Fri", "end_date": ""}
        self.assertEqual(self.send(action="add", **form)[0], 200)
        shown = json.loads(self.ask()[1])["medicines"][0]
        self.assertEqual((shown["times"], shown["days"]), ("8:00 AM, 9:00 PM", "Mon, Fri"))
        before = self.store.medicine(1)["active_from"]
        self.store.db.execute("UPDATE medicines SET active_from=5")
        self.store.db.commit()
        self.assertEqual(self.send(action="edit", **shown)[0], 200)  # nothing changed
        self.assertEqual(self.store.medicine(1)["active_from"], 5)
        self.assertGreater(before, 5)
        status, text = self.send(action="edit", **{**shown, "name": "B", "times": "later"})
        self.assertEqual((status, self.store.medicine(1)["name"]), (400, "A <b>"))  # all or nothing
        self.assertIn("Times", text)
        self.send(action="edit", **{**shown, "dose": "2 pills"})
        self.assertEqual(self.store.medicine(1)["dose"], "2 pills")
        self.send(action="pause", id=1)
        self.assertTrue(self.store.medicine(1)["paused"])
        self.send(action="delete", id=1)
        self.assertIsNone(self.store.medicine(1))
        self.assertEqual(self.send(action="delete", id=1)[0], 400)

    def test_manage_people(self):
        self.assertEqual(self.send(action="add_person", role="parent", name="X", phone="03000000300")[0], 400)
        self.assertEqual(self.send(action="remove_person", role="parent", phone=PARENT)[0], 200)
        self.assertEqual(self.send(action="add_person", role="parent", name="X", phone="0300 0000300")[0], 200)
        self.assertEqual(self.store.parent()["phone"], STRANGER)
        self.assertEqual(self.send(action="add_person", role="boss", name="X", phone="03000000300")[0], 400)

    def test_other_websites_are_refused(self):
        self.assertEqual(self.ask(Host="evil.example")[0], 403)
        self.assertEqual(self.ask("/api/change", {"action": "add"})[0], 403)
        for path in ("/.env", "/medicine.db", "/../.env"):
            self.assertEqual(self.ask(path)[0], 404)
        self.assertEqual(self.ask("/")[0], 200)

    def test_overview(self):
        self.add()
        view = self.store.overview(EIGHT + 10 * MIN)
        self.assertEqual((view["bot"]["label"], view["today"][0]["status"]), ("Not started", "unsent"))
        self.assertEqual(self.store.overview(EIGHT - MIN)["today"][0]["status"], "upcoming")
        self.store.seen("timer", EIGHT)
        self.assertEqual(self.store.bot_health(EIGHT)["label"], "No connection")
        self.store.seen("whatsapp", EIGHT)
        self.assertEqual(self.store.bot_health(EIGHT)["label"], "Working")
        self.assertEqual(self.store.bot_health(EIGHT + 5 * MIN)["label"], "Stopped")
        self.store.tick(EIGHT)
        self.store.answer(1, "taken", EIGHT)
        view = self.store.overview(EIGHT)
        self.assertEqual((view["totals"]["taken"], view["notices"]), (1, []))
        self.assertEqual(view["week"][0]["cells"][-1][0]["status"], "taken")


class FakeWhatsApp(BaseHTTPRequestHandler):
    """Behaves like Meta's server: checks the token and records what was sent."""

    def do_GET(self):
        self.answer({"data": self.server.templates} if "message_templates" in self.path else {"id": "55"})

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.server.failure:
            return self.answer({"error": {"message": "Session has expired"}}, self.server.failure)
        self.server.calls.append((self.path, data))
        if "message_templates" in self.path:
            self.server.templates.append({**data, "status": "PENDING"})
            return self.answer({"id": "1", "status": "PENDING", "category": "UTILITY"})
        self.answer({"messages": [{"id": f"wamid.{len(self.server.calls)}"}]})

    def answer(self, body, status=200):
        if self.headers["Authorization"] != "Bearer SECRET":
            status, body = 401, {"error": {"message": "Bad token"}}
        body = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class Conversation(Base, unittest.TestCase):
    """The real bot code over real HTTP, with Meta's side simulated."""

    def setUp(self):
        self.make_store()
        self.connect()
        self.moment, self.count = EIGHT, 0
        patch = mock.patch.object(bot, "now", lambda: self.moment)
        patch.start()
        self.addCleanup(patch.stop)
        self.meta = ThreadingHTTPServer(("127.0.0.1", 0), FakeWhatsApp)
        self.meta.calls, self.meta.templates, self.meta.failure = [], [], None
        self.serve(self.meta)
        self.api = WhatsApp("SECRET", "55", f"http://127.0.0.1:{self.meta.server_port}")
        self.wake = threading.Event()
        self.hook = self.serve(bot.make_server(0, lambda: core.Store(self.path, TZ), "APP", "VERIFY", "55",
                                               self.wake))

    def tick(self, moment):
        self.moment = moment
        bot.run_once(self.store, self.api)

    def sent(self, phone):
        return [data for path, data in self.meta.calls if data.get("to") == phone]

    def request(self, method, path, body=None, headers=None):
        link = http.client.HTTPConnection("127.0.0.1", self.hook.server_port, timeout=5)
        self.addCleanup(link.close)
        link.request(method, path, body, headers or {})
        answer = link.getresponse()
        return answer.status, answer.read().decode()

    def event(self, secret="APP", number="55", **value):
        body = json.dumps({"object": "whatsapp_business_account", "entry": [{"id": "1", "changes": [{
            "field": "messages", "value": {"metadata": {"phone_number_id": number}, **value}}]}]}).encode()
        sign = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        return self.request("POST", "/webhook", body, {"X-Hub-Signature-256": sign})[0]

    def tap(self, phone, payload, at=None, reply_to="x", message_id=None, **options):
        self.count += 1
        message = {"id": message_id or f"in.{self.count}", "timestamp": str(at or self.moment), "type": "button",
                   "button": {"payload": payload, "text": "x"}, "context": {"id": reply_to}}
        if phone:
            message["from"] = phone
        return self.event(messages=[message], **options)

    def test_full_story(self):
        self.add()
        self.tick(EIGHT)
        message = self.sent(PARENT)[0]["template"]
        self.assertEqual(message["name"], "medicine_reminder")
        self.assertEqual([p["text"] for p in message["components"][0]["parameters"]],
                         ["Dad", "Tablet", "1 pill", "8:00 AM, Mon 28 Dec"])
        self.assertEqual(message["components"][1]["parameters"][0]["payload"], "taken:1")
        self.event(statuses=[{"id": "wamid.1", "status": "delivered", "timestamp": "1"}])
        for m in (15, 30, 45):
            self.tick(EIGHT + m * MIN)
        self.assertEqual(len(self.sent(PARENT)), 3)
        alert = self.sent(FAMILY)[0]["template"]
        self.assertEqual((alert["name"], alert["components"][0]["parameters"][3]["text"]),
                         ("medicine_alert", "Not confirmed."))
        self.moment += 5 * MIN
        self.assertEqual(self.tap(PARENT, "taken:1"), 200)
        self.assertTrue(self.wake.is_set())
        self.tick(self.moment)
        self.assertEqual(self.sent(FAMILY)[-1]["template"]["name"], "medicine_confirmed_late")
        self.assertIn("Taken at 8:50 AM", self.sent(PARENT)[-1]["text"]["body"])
        self.assertEqual(self.store.outbox(), [])

    def test_skip_then_correct_with_reply_button(self):
        self.add()
        self.tick(EIGHT)
        self.tap(PARENT, "skip:1")
        self.tick(EIGHT)
        button = self.sent(PARENT)[-1]["interactive"]["action"]["buttons"][0]["reply"]
        self.assertEqual(button, {"id": "taken:1", "title": "Taken"})
        self.event(messages=[{"id": "r", "from": PARENT, "timestamp": str(EIGHT), "type": "interactive",
                              "interactive": {"type": "button_reply", "button_reply": button}}])
        self.assertEqual(self.store.dose(1)["status"], "taken")

    def test_free_messages_only_within_24_hours(self):
        self.add()
        self.moment = EIGHT - 60 * MIN
        for phone in (PARENT, FAMILY):
            self.event(messages=[{"id": phone, "from": phone, "timestamp": str(self.moment), "type": "text"}])
        self.tick(self.moment)
        self.tick(EIGHT)
        reminder = self.sent(PARENT)[-1]["interactive"]
        self.assertIn("Hello Dad, it is time", reminder["body"]["text"])
        self.assertIn("Medicine: Tablet\nDose: 1 pill\nDue at: 8:00 AM, Mon 28 Dec", reminder["body"]["text"])
        self.assertEqual([b["reply"] for b in reminder["action"]["buttons"]], [
            {"id": "taken:1", "title": "Taken"}, {"id": "later:1", "title": "Later"}, {"id": "skip:1", "title": "Skip"}])
        self.tick(EIGHT + 45 * MIN)
        self.assertIn("Medicine alert for Dad", self.sent(FAMILY)[-1]["text"]["body"])
        self.tick(EIGHT + 24 * 60 * MIN)  # 25 hours after they last wrote
        self.assertEqual(self.sent(PARENT)[-1]["type"], "template")
        self.assertFalse(self.store.can_chat(STRANGER, EIGHT))

    def test_repeated_event_counts_once(self):
        self.add()
        self.tick(EIGHT)
        for _ in range(3):
            self.assertEqual(self.tap(PARENT, "later:1", message_id="same"), 200)
        self.assertEqual(len(self.store.outbox()), 1)

    def test_label_only_and_hidden_phone_number(self):
        self.add()
        self.tick(EIGHT)
        self.tap(None, "Taken", reply_to="unknown")
        self.assertEqual(self.store.dose(1)["status"], "pending")
        self.tap(None, "Taken", reply_to="wamid.1")
        self.assertEqual(self.store.dose(1)["status"], "taken")

    def test_tap_made_while_bot_was_off_uses_tap_time(self):
        self.add()
        self.tick(EIGHT)
        self.tick(EIGHT + 120 * MIN)
        self.tap(PARENT, "taken:1", at=EIGHT + 5 * MIN)
        self.assertEqual(self.store.dose(1)["answered_at"], EIGHT + 5 * MIN)

    def test_strangers_and_forgeries(self):
        self.add()
        self.tick(EIGHT)
        self.assertEqual(self.tap(PARENT, "taken:1", secret="WRONG"), 403)
        self.assertEqual(self.request("POST", "/webhook", b"{}")[0], 403)
        self.assertEqual(self.tap(PARENT, "taken:1", number="99"), 200)
        self.tap(STRANGER, "taken:1")
        self.tap(FAMILY, "taken:1")
        self.assertEqual(self.store.dose(1)["status"], "pending")
        self.tick(EIGHT)
        self.assertEqual(self.sent(STRANGER), [])

    def test_webhook_check(self):
        path = "/webhook?hub.mode=subscribe&hub.challenge=123&hub.verify_token="
        self.assertEqual(self.request("GET", path + "VERIFY"), (200, "123"))
        self.assertEqual(self.request("GET", path + "no")[0], 403)

    def test_whatsapp_failure_is_retried_and_shown(self):
        self.add()
        self.meta.failure = 401
        self.tick(EIGHT)
        self.assertEqual(self.store.dose(1)["reminders"], 0)
        self.assertIn("Session has expired", str(self.store.overview(EIGHT)["notices"]))
        self.tick(EIGHT + 45 * MIN)
        self.assertEqual(len(self.store.outbox()), 1)  # the family alert is kept
        self.meta.failure = None
        self.tick(EIGHT + 47 * MIN)
        self.assertIn("could not be sent", str(self.sent(FAMILY)))
        self.assertEqual(self.store.outbox(), [])

    def test_missing_webhook_is_noticed(self):
        self.add()
        self.tick(EIGHT)
        self.assertIn("Button taps may not", str(self.store.overview(EIGHT + 11 * MIN)["notices"]))
        self.event(statuses=[{"id": "wamid.1", "status": "failed", "errors": [{"title": "Undeliverable"}]}])
        notices = str(self.store.overview(EIGHT + 11 * MIN)["notices"])
        self.assertNotIn("Button taps", notices)
        self.assertIn("Undeliverable", notices)

    def test_timer_thread(self):
        self.add()
        stop = threading.Event()

        def work():
            store = core.Store(self.path, TZ)
            bot.timer(store, self.api, self.wake, stop)
            store.close()
        thread = threading.Thread(target=work)
        thread.start()
        for _ in range(100):
            if self.store.bot_health(EIGHT)["ok"]:
                break
            stop.wait(.05)
        stop.set()
        self.wake.set()
        thread.join(5)
        self.assertTrue(self.store.bot_health(EIGHT)["ok"])
        self.assertEqual(self.store.dose(1)["reminders"], 1)

    def test_templates(self):
        self.assertEqual(set(setup_templates.run(self.api, "77").values()), {"PENDING"})
        self.assertEqual(len(self.meta.calls), 3)
        setup_templates.run(self.api, "77")
        self.assertEqual(len(self.meta.calls), 3)  # nothing is submitted twice
        for name, item in TEMPLATES.items():
            self.assertEqual(item["text"].count("{{"), len(item["example"]), name)
            self.assertLess(len(item["text"]), 700)


if __name__ == "__main__":
    unittest.main()
