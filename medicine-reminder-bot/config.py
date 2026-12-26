"""Settings from .env, shared by the bot and the dashboard."""

import os
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

import core

FOLDER = Path(__file__).resolve().parent
load_dotenv(FOLDER / ".env")


def open_store():
    return core.Store(os.getenv("MEDICINE_DB") or FOLDER / "medicine.db",
                      ZoneInfo(os.getenv("TIMEZONE", "Asia/Karachi")),
                      int(os.getenv("REPEAT_MINUTES", "15")), int(os.getenv("ALERT_MINUTES", "45")))


COUNTRY_CODE = os.getenv("COUNTRY_CODE", "92").lstrip("+")
