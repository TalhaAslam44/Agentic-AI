"""Medicine reminder bot for WhatsApp. Start it with: python bot.py

The main thread is the timer: it sends every message. A second part listens for
button taps from WhatsApp (the webhook), saves them and wakes the timer.
"""

import hashlib
import hmac
import json
import logging
import os
import sys
import threading
import time
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import config
from whatsapp import TEMPLATES, WhatsApp, WhatsAppError, fill

log = logging.getLogger("medicine-bot")
TICK_SECONDS = 15
GIVE_UP = 24 * 3600


def now():
    return int(time.time())


# ---------- sending ----------

def problem_seen(store, problem):
    log.warning("WhatsApp: %s", problem)
    store.seen("problem", now(), str(problem)[:300])


def send_notice(store, api, phone, name, params, payloads=()):
    """Send as a normal, free message if WhatsApp allows it now, otherwise as an approved template."""
    if store.can_chat(phone, now()):
        return api.send_text(phone, fill(name, params), list(zip(payloads, TEMPLATES[name]["buttons"])))
    return api.send_template(phone, name, params, payloads)


def send_reminders(store, api):
    for dose in store.tick(now()):
        parent, fresh = store.parent(), store.dose(dose["id"])
        if not parent or fresh["status"] != "pending" or fresh["next_at"] > now():
            continue  # answered or postponed while we were sending another message
        try:
            wamid = send_notice(
                store, api, parent["phone"], "medicine_reminder",
                [parent["name"], fresh["name"], fresh["dose"], store.when(fresh["due_at"])],
                [f"{action}:{fresh['id']}" for action in ("taken", "later", "skip")])
        except WhatsAppError as problem:
            problem_seen(store, problem)
            store.reminder_failed(fresh["id"], now())
        else:
            store.reminder_sent(fresh["id"], wamid, parent["phone"], now())


def send_outbox(store, api):
    for item in store.outbox(now()):
        content = json.loads(item["content"])
        try:
            if "template" in content:
                wamid = send_notice(store, api, item["phone"], content["template"], content["params"])
            else:
                taken = content["taken"]
                wamid = api.send_text(item["phone"], content["text"], [(f"taken:{taken}", "Taken")] if taken else ())
        except WhatsAppError as problem:
            problem_seen(store, problem)
            # Family alerts are kept: the cause may be fixable, such as an expired token.
            useless = problem.permanent and "text" in content
            if useless or now() - item["created_at"] > GIVE_UP:
                store.outbox_done(item["id"])
            else:
                store.outbox_retry(item["id"], now())
        else:
            store.message_sent(wamid, item["phone"], now())
            store.outbox_done(item["id"])


def run_once(store, api):
    send_reminders(store, api)
    send_outbox(store, api)
    store.seen("timer", now())


def timer(store, api, wake, stop):
    checked = 0
    while not stop.is_set():
        try:
            run_once(store, api)
            if now() - checked >= 60:
                checked = now()
                api.check()
                store.seen("whatsapp", now())
                store.clean_up(now())
        except WhatsAppError as problem:
            problem_seen(store, problem)
        except Exception:
            log.exception("Problem in the reminder timer; trying again")
        wake.wait(TICK_SECONDS)
        wake.clear()


# ---------- receiving ----------

def handle_event(store, event, number_id):
    """Save everything in one webhook call from WhatsApp."""
    for entry in event.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            if change.get("field") != "messages" or value.get("metadata", {}).get("phone_number_id") != number_id:
                continue
            for report in value.get("statuses", []):
                errors = report.get("errors") or [{}]
                store.delivery_report(report["id"], report["status"],
                                      errors[0].get("message") or errors[0].get("title"), now())
            for message in value.get("messages", []):
                kind = message.get("type")
                if kind == "button":
                    payload = message["button"].get("payload")
                elif kind == "interactive":
                    payload = message["interactive"].get("button_reply", {}).get("id")
                elif kind in ("text", "audio", "image", "video", "document"):
                    payload = None
                else:
                    continue  # reactions, stickers and system notes need no answer
                store.receive(message["id"], message.get("from"), message.get("context", {}).get("id"),
                              payload, int(message["timestamp"]), now())
    store.seen("webhook", now())


class Webhook(BaseHTTPRequestHandler):
    timeout = 20
    # set by make_server:
    open_store = app_secret = verify_token = number_id = wake = None

    def reply(self, status, text=""):
        body = text.encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        """Meta calls this once, to check that the address is ours."""
        address = urlsplit(self.path)
        query = {key: values[0] for key, values in parse_qs(address.query).items()}
        given = query.get("hub.verify_token", "")
        if address.path == "/webhook" and hmac.compare_digest(given.encode(), self.verify_token.encode()):
            self.reply(200, query.get("hub.challenge", ""))
        else:
            self.reply(403)

    def do_POST(self):
        size = self.headers.get("Content-Length", "")
        if self.path != "/webhook" or not size.isdecimal() or int(size) > 3_000_000:
            self.reply(400)
            return
        body = self.rfile.read(int(size))
        expected = "sha256=" + hmac.new(self.app_secret.encode(), body, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(self.headers.get("X-Hub-Signature-256", "").encode(), expected.encode()):
            self.reply(403)  # not from WhatsApp
            return
        try:
            with closing(self.open_store()) as store:
                handle_event(store, json.loads(body), self.number_id)
        except Exception:
            log.exception("Could not save a WhatsApp event; WhatsApp will send it again")
            self.reply(500)
            return
        self.reply(200)
        self.wake.set()

    def log_message(self, *args):
        pass


def make_server(port, open_store, app_secret, verify_token, number_id, wake):
    handler = type("Handler", (Webhook,), {
        "open_store": staticmethod(open_store), "app_secret": app_secret, "verify_token": verify_token,
        "number_id": number_id, "wake": wake})
    return ThreadingHTTPServer(("127.0.0.1", port), handler)


def main():
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(message)s")
    names = ("WHATSAPP_TOKEN", "PHONE_NUMBER_ID", "APP_SECRET", "VERIFY_TOKEN")
    token, number_id, app_secret, verify_token = values = [os.getenv(name, "").strip() for name in names]
    missing = [name for name, value in zip(names, values) if not value]
    if missing:
        sys.exit(f"Missing in .env: {', '.join(missing)}. See README.md.")
    port, wake, stop = int(os.getenv("WEBHOOK_PORT", "8080")), threading.Event(), threading.Event()
    server = make_server(port, config.open_store, app_secret, verify_token, number_id, wake)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"The bot is running and listens for WhatsApp on http://127.0.0.1:{port}/webhook\n"
          "Keep this window open. Press Ctrl+C to stop.", flush=True)
    try:
        with closing(config.open_store()) as store:
            timer(store, WhatsApp(token, number_id), wake, stop)
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
