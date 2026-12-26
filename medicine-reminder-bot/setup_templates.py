"""Submits the message wording to WhatsApp for approval, or shows its status.

Also links the WhatsApp account to your app, so that button taps reach the bot.

Run once after filling in .env, then again later to see whether it is approved.
"""

import os
import sys

import config  # noqa: F401  (loads .env)
from whatsapp import LANGUAGE, TEMPLATES, WhatsApp, WhatsAppError


def template_request(name):
    item = TEMPLATES[name]
    parts = [{"type": "BODY", "text": item["text"], "example": {"body_text": [item["example"]]}}]
    if item["buttons"]:
        parts.append({"type": "BUTTONS", "buttons": [{"type": "QUICK_REPLY", "text": b} for b in item["buttons"]]})
    return {"name": name, "language": LANGUAGE, "category": "UTILITY", "components": parts}


def run(api, account):
    """Submit what is missing. Returns {name: status}."""
    listed = api.call(f"{account}/message_templates?fields=name,status,language,category&limit=200")["data"]
    known = {t["name"]: t for t in listed if t["language"] == LANGUAGE}
    result = {}
    for name in TEMPLATES:
        item = known.get(name) or api.call(f"{account}/message_templates", template_request(name))
        result[name] = item.get("status", "PENDING")
        if item.get("category", "UTILITY") != "UTILITY":
            result[name] += f" (WhatsApp changed it to {item['category']}, which can cost more)"
    return result


def main():
    token, account = os.getenv("WHATSAPP_TOKEN"), os.getenv("WHATSAPP_ACCOUNT_ID")
    if not token or not account:
        sys.exit("Fill in WHATSAPP_TOKEN and WHATSAPP_ACCOUNT_ID in .env first (see README.md).")
    try:
        api = WhatsApp(token, "")
        api.call(f"{account}/subscribed_apps", {})
        print("WhatsApp account linked to your app.")
        for name, status in run(api, account).items():
            print(f"{name}: {status}")
    except WhatsAppError as problem:
        sys.exit(f"WhatsApp refused: {problem}")
    print("All three must say APPROVED before reminders can be sent.")


if __name__ == "__main__":
    main()
