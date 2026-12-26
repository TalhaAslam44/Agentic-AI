"""The local web page: upload, approve, ask questions.

Run:  python app.py   then open http://127.0.0.1:8770
It listens on this PC only and has no password, so do not expose it online.
"""

import json
import re
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from agent import Agent
from config import DB_PATH, HERE, IMAGES, PORT
from gemini import AIError, make_client
from reader import prepare_image, read_bill
from store import CATEGORIES, BillError, Store

MAX_PHOTO = 15 * 1024 * 1024
MAX_JSON = 20_000


class App:
    def __init__(self, store, images, client_factory=make_client):
        self.store, self.images = store, Path(images)
        self.images.mkdir(parents=True, exist_ok=True)
        self._factory, self._client, self._agent = client_factory, None, None
        self._lock = threading.Lock()

    def client(self):
        with self._lock:
            if self._client is None:
                self._client = self._factory()
                self._agent = Agent(self._client, self.store)
            return self._client

    def agent(self):
        self.client()
        return self._agent

    def state(self):
        today = self.store.today()
        month = today.replace(day=1).isoformat()
        return {
            "today": today.isoformat(), "categories": CATEGORIES,
            "drafts": self.store.drafts(), "due": self.store.due(7),
            "this_month": self.store.totals(date_from=month, date_to=today.isoformat()),
            "months": self.store.totals(group_by="month"),
            **self.store.search(limit=200),
        }

    def upload(self, data):
        jpeg = prepare_image(data)
        fields = read_bill(self.client(), jpeg)
        name = secrets.token_hex(12) + ".jpg"
        (self.images / name).write_bytes(jpeg)
        try:
            return {"id": self.store.add_draft(fields, image=name)}
        except Exception:
            (self.images / name).unlink(missing_ok=True)
            raise

    def blank(self, body):
        return {"id": self.store.add_draft({"bill_date": self.store.today().isoformat()})}

    def approve(self, body):
        self.store.approve(_id(body), body)

    def paid(self, body):
        self.store.set_paid(_id(body), body.get("paid") is True)

    def delete(self, body):
        name = self.store.delete(_id(body))
        if name:
            (self.images / name).unlink(missing_ok=True)

    def chat(self, body):
        question = str(body.get("question") or "").strip()
        if not question or len(question) > 1000:
            raise BillError("Write a question of up to 1,000 characters")
        return self.agent().answer(question)

    def reset(self, body):
        if self._agent:
            self._agent.reset()


def _id(body):
    if type(body.get("id")) is not int:
        raise BillError("The bill number is missing")
    return body["id"]


def make_server(app, port=PORT):
    actions = {f"/api/{name}": getattr(app, name)
               for name in ("blank", "approve", "paid", "delete", "chat", "reset")}

    class Handler(BaseHTTPRequestHandler):
        def send(self, status, body, kind="application/json"):
            if kind == "application/json":
                body = json.dumps(body, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy",
                             "default-src 'none'; img-src 'self'; connect-src 'self'; "
                             "style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
                             "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            self.end_headers()
            self.wfile.write(body)

        def local(self):
            """Refuse other websites that try to reach this page through the browser."""
            port = self.server.server_port
            hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
            origin = self.headers.get("Origin")
            return self.headers.get("Host") in hosts and (
                origin is None or origin in {f"http://{h}" for h in hosts})

        def do_GET(self):
            if not self.local():
                return self.send(403, {"error": "Not allowed"})
            if self.path == "/":
                return self.send(200, (HERE / "index.html").read_bytes(), "text/html; charset=utf-8")
            if self.path == "/api/state":
                return self.send(200, app.state())
            match = re.fullmatch(r"/image/(\d{1,12})", self.path)
            name = match and app.store.image(int(match[1]))
            if name and (app.images / name).is_file():
                return self.send(200, (app.images / name).read_bytes(), "image/jpeg")
            self.send(404, {"error": "Not found"})

        def do_POST(self):
            upload = self.path == "/api/upload"
            # Browsers cannot send this header from another site without asking us first.
            if not self.local() or self.headers.get("X-Bill-Agent") != "1":
                self.close_connection = True
                return self.send(403, {"error": "Not allowed"})
            if not upload and self.path not in actions:
                self.close_connection = True
                return self.send(404, {"error": "Not found"})
            try:
                length = int(self.headers.get("Content-Length", ""))
            except ValueError:
                length = -1
            if not 0 <= length <= (MAX_PHOTO if upload else MAX_JSON):
                self.close_connection = True
                return self.send(413, {"error": "That is too large (photos: 15 MB at most)"})
            data = self.rfile.read(length)
            try:
                if upload:
                    result = app.upload(data)
                else:
                    body = json.loads(data or b"{}")
                    if not isinstance(body, dict):
                        raise BillError("The request was not understood")
                    result = actions[self.path](body)
                self.send(200, result or {"ok": True})
            except (json.JSONDecodeError, UnicodeDecodeError):
                self.send(400, {"error": "The request was not understood"})
            except BillError as error:
                self.send(400, {"error": str(error)})
            except AIError as error:
                self.send(502, {"error": str(error)})
            except Exception:
                self.send(500, {"error": "Something went wrong. See the terminal for details."})
                raise

        def log_message(self, *args):
            pass

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


if __name__ == "__main__":
    server = make_server(App(Store(DB_PATH), IMAGES))
    print(f"Bill agent: http://127.0.0.1:{PORT}   (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopped")
