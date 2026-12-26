"""Settings, read from .env in this folder."""

import os
from pathlib import Path

from dotenv import load_dotenv

HERE = Path(__file__).resolve().parent
load_dotenv(HERE / ".env")

# The lite model answers in seconds. The larger gemini-3.6-flash was often busy on the free tier.
MODEL = os.environ.get("GEMINI_MODEL") or "gemini-3.5-flash-lite"
DATA = HERE / "data"          # git-ignored: your bills never go to GitHub
DB_PATH = DATA / "bills.db"
IMAGES = DATA / "images"
PORT = 8770
