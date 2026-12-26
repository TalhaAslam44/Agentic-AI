"""Private web dashboard for the family. Start it with: python dashboard.py

It is a separate program from the bot on purpose: it can still tell you when the
bot has stopped. It only answers this computer, never the network.
"""

import json
import os
import time
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import config
import core

PAGE = config.FOLDER / "dashboard.html"


class BadInput(Exception):
    pass


def read_medicine(data, store, now, old=None):
    """Check the form. When editing, only fields that changed are checked and returned."""
    readers = {"name": core.parse_text, "dose": core.parse_text, "times": core.parse_times,
               "days": core.parse_days,
               "end_date": lambda text: core.parse_end(text or "none", store.today(now))}
    values = {}
    for field, reader in readers.items():
        text = data.get(field)
        if not isinstance(text, str):
            raise BadInput(f"Missing: {field}")
        if old and text.strip() == old[field]:
            continue
        try:
            values[field] = reader(text)
        except ValueError as problem:
            raise BadInput(f"{field.replace('_', ' ').capitalize()}: {problem}") from None
    return values


def change(store, data, now):
    """Carry out one action from the page."""
    action = data.get("action")
    if action in ("add_person", "remove_person"):
        fields = [data.get(key) for key in ("phone", "role", "name")]
        if not all(isinstance(value, str) for value in fields[:2]):
            raise BadInput("Invalid request.")
        phone, role, name = fields
        if action == "remove_person":
            store.remove_person(phone, role)
            return
        try:
            store.add_person(core.parse_phone(phone, config.COUNTRY_CODE), role, core.parse_text(name or ""), now)
        except ValueError as problem:
            raise BadInput(str(problem)) from None
        return
    if action == "add":
        store.add_medicine(**read_medicine(data, store, now), now=now)
        return
    med = store.medicine(data["id"]) if isinstance(data.get("id"), int) else None
    if not med:
        raise BadInput("That medicine no longer exists.")
    if action == "edit":
        for field, value in read_medicine(data, store, now, store.medicine_form(med)).items():
            store.edit_medicine(med["id"], field, value, now)
    elif action in ("pause", "resume"):
        store.set_paused(med["id"], action == "pause", now)
    elif action == "delete":
        store.delete_medicine(med["id"])
    else:
        raise BadInput("Unknown action.")


class Handler(BaseHTTPRequestHandler):
    open_store = staticmethod(config.open_store)

    def reply(self, status, body, kind="application/json"):
        if kind == "application/json":
            body = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                         "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)

    def allowed(self):
        """Stop other websites open in the browser from reaching this page."""
        port = self.server.server_port
        if self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return True
        self.reply(403, {"error": "Open the dashboard at http://127.0.0.1"})
        return False

    def do_GET(self):
        if not self.allowed():
            return
        if self.path == "/":
            self.reply(200, PAGE.read_bytes(), "text/html")
        elif self.path == "/api/state":
            with closing(self.open_store()) as store:
                self.reply(200, store.overview(int(time.time())))
        else:
            self.reply(404, {"error": "Not found"})

    def do_POST(self):
        if not self.allowed():
            return
        # Browsers do not let another website send this header here.
        if self.path != "/api/change" or self.headers.get("X-Medicine-Dashboard") != "1":
            self.reply(403, {"error": "Not allowed"})
            return
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 10_000:
                raise BadInput("Invalid request.")
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise BadInput("Invalid request.")
            with closing(self.open_store()) as store:
                change(store, data, int(time.time()))
            self.reply(200, {"ok": True})
        except BadInput as problem:
            self.reply(400, {"error": str(problem)})
        except ValueError:
            self.reply(400, {"error": "Invalid request."})

    def log_message(self, *args):
        pass


def main():
    port = int(os.getenv("DASHBOARD_PORT", "8765"))
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"Dashboard: http://127.0.0.1:{port}\nKeep this window open. Press Ctrl+C to stop.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
