"""Load the contact lists and check every entry.

A wrong number is worse than no number, so nothing is built if a check fails.
"""

import json
import re
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
CONTACTS = HERE / "data" / "contacts.json"
HOSPITALS = HERE / "data" / "hospitals.json"
OFFICES = HERE / "data" / "offices.json"
GUIDES = HERE / "data" / "guides.json"
FACTS = HERE / "data" / "facts.json"
FLAGS = HERE / "data" / "flags.json"  # written by watch.py

# Websites run by the government or by a state utility company.
OFFICIAL_SITES = (".gov.pk", ".gop.pk", "iesco.com.pk", "sngpl.com.pk", "nepra.org.pk", "pitc.com.pk")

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
    if re.fullmatch(r"0800\d{5}", digits):  # toll-free, dialled as it is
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


def is_official(url):
    host = urlsplit(str(url)).hostname or ""
    return str(url).startswith("https://") and any(
        host == site.lstrip(".") or host.endswith("." + site.lstrip(".")) for site in OFFICIAL_SITES)


def _official(url):
    if not is_official(url):
        raise ValueError(f"{url!r} is not an official website")


def _collect(entry, tests):
    problems = []
    for test in tests:
        try:
            test()
        except (ValueError, TypeError, KeyError) as error:
            problems.append(f"{entry.get('id', '?')}: {error}")
    return problems


def _need(entry, *names):
    for name in names:
        if not str(entry.get(name) or "").strip():
            raise ValueError(f"{name} is missing")


def check_office(o):
    tests = [lambda: _need(o, "id", "name_en", "name_ur", "does_en", "does_ur", "area",
                           "complain_en", "complain_ur"),
             lambda: _date(o["checked"]), lambda: _official(o["source"]), lambda: _official(o["website"])]
    tests += [lambda p=p: dial(p) for p in o.get("phones", [])]
    if o.get("complain_link"):
        tests.append(lambda: _official(o["complain_link"]))
    return _collect(o, tests)


def check_guide(g, office_ids):
    tests = [lambda: _need(g, "id", "title_en", "title_ur", "words", "area"), lambda: _date(g["checked"])]
    if not g.get("steps"):
        tests.append(lambda: _need(g, "steps"))
    for step in g.get("steps", []):
        tests.append(lambda s=step: _need(s, "en", "ur", "source"))
        # A step from any other website must be marked, so the page can say so.
        if step.get("confirmed", True) and not step.get("read_on"):
            tests.append(lambda s=step: _official(s["source"]))
    for part in ("bring", "cost"):
        if g.get(part):
            tests.append(lambda p=part: _official(g[f"{p}_source"]))
            tests += [lambda line=line: _need(line, "en", "ur") for line in g[part]]
    if bool(g.get("note_en")) != bool(g.get("note_ur")):
        tests.append(lambda: _need(g, "note_en", "note_ur"))
    problems = _collect(g, tests)
    problems += [f"{g.get('id')}: unknown office {i}" for i in g.get("offices", []) if i not in office_ids]
    return problems


def check_fact(f, office_ids):
    tests = [lambda: _need(f, "id", "title", "text", "words"), lambda: _date(f["checked"]),
             lambda: _official(f["source"])]
    if f.get("until"):
        tests.append(lambda: date.fromisoformat(f["until"]))
    problems = _collect(f, tests)
    return problems + [f"{f.get('id')}: unknown office {i}" for i in f["offices"] if i not in office_ids]


def load_facts(office_ids):
    """Short extra facts for the Ask page. "until" is the last day a fact is true."""
    facts = json.loads(FACTS.read_text(encoding="utf-8"))
    ids = [f.get("id") for f in facts]
    problems = [p for f in facts for p in check_fact(f, office_ids)]
    problems += [f"{i}: used twice" for i in sorted({i for i in ids if ids.count(i) > 1})]
    if problems:
        raise SystemExit("Fix these entries first:\n  " + "\n  ".join(problems))
    return facts


def load_flags():
    """What the weekly check found missing, and since when: {"office:nadra:phone:1777": "2027-01-08"}."""
    return json.loads(FLAGS.read_text(encoding="utf-8")) if FLAGS.exists() else {}


def flagged(flags, *parts):
    """The outdated values of one entry, such as flagged(flags, "office", "nadra", "phone")."""
    start = ":".join(parts) + ":"
    return [key.rsplit(":", 1)[1] for key in flags if key.startswith(start)]


def recheck(hospitals, flags):
    """A detail that left its official page is unconfirmed again, until a person checks it."""
    return [h | ({"phone_status": "unconfirmed"} if h["phone"] in flagged(flags, "hospital", h["id"], "phone") else {})
            | ({"emergency_status": "unconfirmed"} if flagged(flags, "hospital", h["id"], "emergency") else {})
            for h in hospitals]


def guide_ok(guide):
    return all(step.get("confirmed", True) for step in guide["steps"])


def load_help():
    """Return the offices and the guides."""
    offices = json.loads(OFFICES.read_text(encoding="utf-8"))
    guides = json.loads(GUIDES.read_text(encoding="utf-8"))
    ids = [o.get("id") for o in offices]
    problems = [p for o in offices for p in check_office(o)]
    problems += [p for g in guides for p in check_guide(g, ids)]
    for names in (ids, [g.get("id") for g in guides]):
        problems += [f"{i}: used twice" for i in sorted({i for i in names if names.count(i) > 1})]
    if problems:
        raise SystemExit("Fix these entries first:\n  " + "\n  ".join(problems))
    return offices, guides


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


def save(path, entries):
    path.write_text(json.dumps(entries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def phone_ok(h):
    return bool(h["phone"]) and h["phone_status"] in CONFIRMED


def emergency_ok(h):
    return h["emergency_status"] in CONFIRMED


def public_view(hospitals):
    """What strangers may see: confirmed emergency departments, confirmed numbers only."""
    return [h if phone_ok(h) else h | {"phone": None} for h in hospitals if emergency_ok(h)]
