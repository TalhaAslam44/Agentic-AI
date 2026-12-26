"""Settings, read from .env in this folder."""

import os
from pathlib import Path

from dotenv import load_dotenv

HERE = Path(__file__).resolve().parent
load_dotenv(HERE / ".env")

MODEL = os.environ.get("GEMINI_MODEL") or "gemini-3.6-flash"
DATA = HERE / "data"          # git-ignored: your bills never go to GitHub
DB_PATH = DATA / "bills.db"
IMAGES = DATA / "images"
PORT = 8770
