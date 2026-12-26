"""Tests for the local web server, with a simulated Gemini."""

import http.client
import json
import threading
import unittest
from pathlib import Path

from google.genai import types

from app import MAX_PHOTO, App, make_server
from gemini import AIError
from test_reader import FakeGemini, api_error, fields, photo, reply
from test_store import Base, bill


class AppTests(Base):
    def start(self, *replies, factory=None):
        images = Path(self.store.path).parent / "images"
        self.app = App(self.store, images, factory or (lambda: FakeGemini(*replies)))
        server = make_server(self.app, port=0)
        self.port = server.server_port
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02},
                         daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        self.addCleanup(connection.close)
        connection.request(method, path, body, headers or {})
        response = connection.getresponse()
        data = response.read()
        if response.headers["Content-Type"] == "application/json":
            data = json.loads(data)
        return response.status, data

    def post(self, path, body=None, **headers):
        body = body if isinstance(body, bytes) else json.dumps(body or {})
        return self.request("POST", path, body, {"X-Bill-Agent": "1"} | headers)

    def test_upload_check_approve_delete(self):
        self.start(reply(fields()))
        status, made = self.post("/api/upload", photo())
        self.assertEqual(status, 200)
        state = self.request("GET", "/api/state")[1]
        self.assertEqual((len(state["drafts"]), state["matching"]), (1, 0))
        self.assertEqual(self.request("GET", f"/image/{made['id']}")[1][:2], b"\xff\xd8")
        self.assertEqual(self.post("/api/approve", bill(id=made["id"], amount="4000"))[0], 200)
        state = self.request("GET", "/api/state")[1]
        self.assertEqual(state["this_month"][0]["total"], "4000.00")
        self.post("/api/paid", {"id": made["id"], "paid": True})
        self.assertEqual(self.request("GET", "/api/state")[1]["bills"][0]["state"], "paid")
        self.post("/api/delete", {"id": made["id"]})
        self.assertEqual(list(self.app.images.iterdir()), [])
        self.assertEqual(self.request("GET", f"/image/{made['id']}")[0], 404)

    def test_failed_reading_leaves_nothing_behind(self):
        self.start(api_error(429))
        status, body = self.post("/api/upload", photo())
        self.assertEqual(status, 502)
        self.assertIn("free Gemini limit", body["error"])
        self.assertEqual(list(self.app.images.iterdir()), [])
        self.assertEqual(self.store.drafts(), [])

    def test_chat(self):
        self.start(reply(types.Part(text="No saved bills match.")))
        self.assertEqual(self.post("/api/chat", {"question": "Any bills?"}),
                         (200, {"answer": "No saved bills match.", "steps": []}))
        self.assertEqual(self.post("/api/chat", {"question": " "})[0], 400)

    def test_page_works_without_a_key(self):
        def no_key():
            raise AIError("No Gemini key found.")
        self.start(factory=no_key)
        self.assertEqual(self.request("GET", "/api/state")[0], 200)
        self.assertEqual(self.post("/api/blank")[0], 200)
        self.assertEqual(self.post("/api/chat", {"question": "Hi"})[0], 502)

    def test_other_websites_are_refused(self):
        self.start()
        self.assertEqual(self.request("GET", "/api/state", headers={"Host": "evil.example"})[0], 403)
        self.assertEqual(self.post("/api/blank", Origin="https://evil.example")[0], 403)
        self.assertEqual(self.request("POST", "/api/blank", "{}")[0], 403)
        self.assertEqual(self.store.drafts(), [])

    def test_bad_requests(self):
        self.start()
        for path in ("/../.env", "/.env", "/image/../bills.db", "/image/1", "/data/bills.db"):
            with self.subTest(path):
                self.assertEqual(self.request("GET", path)[0], 404)
        self.assertEqual(self.post("/api/blank", b"{oops")[0], 400)
        self.assertEqual(self.post("/api/blank", b"[1]")[0], 400)
        self.assertEqual(self.post("/api/delete", {"id": "1"})[0], 400)
        self.assertEqual(self.post("/api/upload", b"not a photo")[0], 400)
        headers = {"X-Bill-Agent": "1", "Content-Length": str(MAX_PHOTO + 1)}
        self.assertEqual(self.request("POST", "/api/upload", b"", headers)[0], 413)


if __name__ == "__main__":
    unittest.main()
