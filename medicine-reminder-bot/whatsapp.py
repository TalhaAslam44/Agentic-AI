"""Talks to WhatsApp's official Cloud API."""

import json
import os
import re
import urllib.error
import urllib.request

LANGUAGE = "en"
SAFETY = "Do not take a double dose. For a missed dose, follow the doctor's or pharmacist's instructions."

# WhatsApp only allows approved wording for messages we start. setup_templates.py submits these.
TEMPLATES = {
    "medicine_reminder": {
        "text": "Hello {{1}}, it is time for your medicine.\n\nMedicine: {{2}}\nDose: {{3}}\nDue at: {{4}}\n\n"
                "Please tap a button to answer. " + SAFETY,
        "example": ["Ahmed", "Vitamin D", "1 tablet after breakfast", "8:00 AM, Mon 28 Dec"],
        "buttons": ["Taken", "Later", "Skip"]},
    "medicine_alert": {
        "text": "Medicine alert for {{1}}.\n\nMedicine: {{2}}\nDue at: {{3}}\nStatus: {{4}}\n\n"
                "Please call and check. " + SAFETY,
        "example": ["Ahmed", "Vitamin D (1 tablet)", "8:00 AM, Mon 28 Dec", "Not confirmed."],
        "buttons": []},
    "medicine_confirmed_late": {
        "text": "Medicine update for {{1}}.\n\nMedicine: {{2}}\nDue at: {{3}}\nConfirmed as taken at: {{4}}\n\n"
                "You were alerted about this dose earlier.",
        "example": ["Ahmed", "Vitamin D (1 tablet)", "8:00 AM, Mon 28 Dec", "9:10 AM, Mon 28 Dec"],
        "buttons": []},
}


def fill(name, params):
    """The text of a template with its {{1}}, {{2}}... filled in."""
    return re.sub(r"\{\{(\d+)\}\}", lambda match: params[int(match[1]) - 1], TEMPLATES[name]["text"])


class WhatsAppError(Exception):
    def __init__(self, text, permanent=False):
        super().__init__(text)
        self.permanent = permanent


class WhatsApp:
    def __init__(self, token, phone_number_id, base=None):
        self.token, self.number = token, phone_number_id
        self.base = base or f"https://graph.facebook.com/{os.getenv('GRAPH_VERSION', 'v27.0')}"

    def call(self, path, data=None):
        request = urllib.request.Request(
            f"{self.base}/{path}", json.dumps(data).encode() if data is not None else None,
            {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=20) as answer:
                return json.load(answer)
        except urllib.error.HTTPError as problem:
            try:
                error = json.load(problem)["error"]
                text = f"{error.get('message')} {(error.get('error_data') or {}).get('details', '')}".strip()
            except (ValueError, KeyError, TypeError, AttributeError, OSError):
                text = f"HTTP {problem.code}"
            raise WhatsAppError(text, permanent=problem.code in (400, 403, 404)) from None
        except (OSError, ValueError) as problem:
            raise WhatsAppError(f"Can't reach WhatsApp: {problem}") from None

    def _send(self, phone, message):
        result = self.call(f"{self.number}/messages",
                           {"messaging_product": "whatsapp", "recipient_type": "individual", "to": phone, **message})
        try:
            return result["messages"][0]["id"]
        except (KeyError, IndexError, TypeError):
            raise WhatsAppError("WhatsApp sent an unexpected answer") from None

    def send_template(self, phone, name, params, payloads=()):
        parts = [{"type": "body", "parameters": [{"type": "text", "text": p} for p in params]}]
        for index, payload in enumerate(payloads):
            parts.append({"type": "button", "sub_type": "quick_reply", "index": str(index),
                          "parameters": [{"type": "payload", "payload": payload}]})
        return self._send(phone, {"type": "template", "template": {
            "name": name, "language": {"code": LANGUAGE}, "components": parts}})

    def send_text(self, phone, text, buttons=()):
        """Only allowed within 24 hours of the person's last message. Buttons are (id, title) pairs."""
        if not buttons:
            return self._send(phone, {"type": "text", "text": {"body": text}})
        return self._send(phone, {"type": "interactive", "interactive": {
            "type": "button", "body": {"text": text},
            "action": {"buttons": [{"type": "reply", "reply": {"id": key, "title": title}} for key, title in buttons]}}})

    def check(self):
        self.call(f"{self.number}?fields=id")
