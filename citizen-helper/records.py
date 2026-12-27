"""Load the contact lists and check every entry.

A wrong number is worse than no number, so nothing is built if a check fails.
"""

import json
import re
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONTACTS = HERE / "data" / "contacts.json"
HOSPITALS = HERE / "data" / "hospitals.json"

STALE_DAYS = 90
# A box around Islamabad and Rawalpindi: a location outside it is a typing mistake.
BOX = (33.40, 33.85, 72.75, 73.45)
# official: on the organization's own or a government website
# called: someone phoned and confirmed it     no: they said there is no emergency department
CONFIRMED = ("official", "called")
PHONE_STATUSES = CONFIRMED + ("unconfirmed",)
EMERGENCY_STATUSES = CONFIRMED + ("unconfirmed", "no")


def dial(phone):
    """The number a phone should dial: short codes as they are, the rest with +92."""
    digits = re.sub(r"\D", "", phone)
    if re.fullmatch(r"[1-9]\d{1,3}", digits):
        return digits
    if re.fullmatch(r"0\d{9,11}", digits):
        return "+92" + digits[1:]
    raise ValueError(f"'{phone}' is not a Pakistani number")


def dial_hospital(phone):
    """Like dial, but refuses 2- and 3-digit codes: for a hospital that is a typing slip."""
    number = dial(phone)
    if len(number) < 4:
        raise ValueError(f"'{phone}' is too short for a hospital")
    return number


def _date(value):
    day = date.fromisoformat(value)
    if day > date.today():
        raise ValueError(f"{value} is in the future")
    return day


def _link(value):
    if not str(value).startswith("https://"):
        raise ValueError(f"the source must be an https link, not {value!r}")


def check(entry, hospital):
    """Return a list of problems in one entry."""
    problems = []

    def test(action, *args):
        try:
            action(*args)
        except (ValueError, TypeError, KeyError) as error:
            problems.append(f"{entry.get('id', '?')}: {error}")

    def need(*names):
        for name in names:
            if not str(entry.get(name) or "").strip():
                raise ValueError(f"{name} is missing")

    test(need, "id", "name_en", "name_ur", "area", "checked")
    if entry.get("checked"):
        test(_date, entry["checked"])
    if not hospital:
        test(need, "phone", "for_en", "for_ur")
        test(lambda: dial(entry["phone"]))
        test(lambda: _link(entry["source"]))
        if entry.get("status") != "official":
            problems.append(f"{entry.get('id')}: a helpline needs an official source")
        return problems

    test(need, "kind", "address")
    if entry.get("kind") not in ("general", "heart", "eye"):
        problems.append(f"{entry['id']}: kind must be general, heart or eye")
    lat, lon = entry.get("lat"), entry.get("lon")
    if not (isinstance(lat, float) and isinstance(lon, float)
            and BOX[0] < lat < BOX[1] and BOX[2] < lon < BOX[3]):
        problems.append(f"{entry['id']}: the location is outside Islamabad and Rawalpindi")
    test(lambda: _link(entry["map_source"]))
    if entry.get("phone"):
        test(lambda: dial_hospital(entry["phone"]))
        test(lambda: _link(entry["phone_source"]))
        if entry.get("phone_status") not in PHONE_STATUSES:
            problems.append(f"{entry['id']}: phone_status is wrong")
    if entry.get("emergency_status") not in EMERGENCY_STATUSES:
        problems.append(f"{entry['id']}: emergency_status is wrong")
    if entry.get("emergency_status") == "official":
        test(lambda: _link(entry["emergency_source"]))
    if entry.get("called_on"):
        test(_date, entry["called_on"])
    elif "called" in (entry.get("phone_status"), entry.get("emergency_status")):
        problems.append(f"{entry['id']}: called_on is missing")
    return problems


def load():
    contacts = json.loads(CONTACTS.read_text(encoding="utf-8"))
    hospitals = json.loads(HOSPITALS.read_text(encoding="utf-8"))
    problems = [p for c in contacts for p in check(c, hospital=False)]
    problems += [p for h in hospitals for p in check(h, hospital=True)]
    ids = [e.get("id") for e in contacts + hospitals]
    problems += [f"{i}: used twice" for i in sorted({i for i in ids if ids.count(i) > 1})]
    if problems:
        raise SystemExit("Fix these entries first:\n  " + "\n  ".join(problems))
    return contacts, hospitals


def save_hospitals(hospitals):
    HOSPITALS.write_text(json.dumps(hospitals, ensure_ascii=False, indent=2) + "\n",
                         encoding="utf-8", newline="\n")


def phone_ok(h):
    return bool(h["phone"]) and h["phone_status"] in CONFIRMED


def emergency_ok(h):
    return h["emergency_status"] in CONFIRMED


def public_view(hospitals):
    """What strangers may see: confirmed emergency departments, confirmed numbers only."""
    return [h if phone_ok(h) else h | {"phone": None} for h in hospitals if emergency_ok(h)]
