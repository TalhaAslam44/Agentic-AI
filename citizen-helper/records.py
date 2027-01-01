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

# Websites run by a government or by an electricity or gas company. gop, gos, gob, gok and gog are
# the governments of Punjab, Sindh, Balochistan, Azad Kashmir and Gilgit-Baltistan.
OFFICIAL_SITES = (".gov.pk", ".gop.pk", ".gos.pk", ".gob.pk", ".gok.pk", ".gog.pk", "iesco.com.pk", "sngpl.com.pk",
                  "ssgc.com.pk", "ke.com.pk", "nepra.org.pk", "pitc.com.pk")

REGIONS = {"ict": ("Islamabad", "اسلام آباد"), "punjab": ("Punjab", "پنجاب"), "sindh": ("Sindh", "سندھ"),
           "kp": ("Khyber Pakhtunkhwa", "خیبر پختونخوا"), "balochistan": ("Balochistan", "بلوچستان"),
           "ajk": ("Azad Kashmir", "آزاد کشمیر"), "gb": ("Gilgit-Baltistan", "گلگت بلتستان")}
EVERYWHERE = tuple(REGIONS)
# What an entry's "area" may say: the Urdu words, and the regions it covers.
AREAS = {en: (ur, (key,)) for key, (en, ur) in REGIONS.items()} | {
    "All Pakistan": ("پورا پاکستان", EVERYWHERE),
    "Motorways and national highways": ("موٹرویز اور قومی شاہراہیں", EVERYWHERE),
    "Islamabad and Rawalpindi": ("اسلام آباد اور راولپنڈی", ("ict", "punjab")),
    "Karachi": ("کراچی", ("sindh",)),
    "Peshawar": ("پشاور", ("kp",)),
}

STALE_DAYS = 90
# South, north, west and east edges: a hospital outside its region's box is a typing mistake.
BOXES = {"ict": (33.40, 33.85, 72.75, 73.45), "punjab": (27.7, 34.1, 69.3, 75.4), "sindh": (23.6, 28.6, 66.6, 71.2),
         "kp": (31.0, 36.9, 69.2, 74.2), "balochistan": (24.8, 32.1, 60.8, 70.4), "ajk": (32.7, 35.2, 73.3, 75.0),
         "gb": (34.5, 37.1, 72.5, 77.9)}
# official: on the organization's own or a government website
# called: someone phoned and confirmed it     no: they said there is no emergency department
CONFIRMED = ("official", "called")
PHONE_STATUSES = CONFIRMED + ("unconfirmed",)
KINDS = ("general", "heart", "eye", "children")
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


def sources(entry):
    """{region: link}. A number several regions share has one link for each, so it is confirmed in each."""
    return entry.get("sources") or {"": entry["source"]}


def regions(entry):
    """Where an entry applies. One with a link for each region applies exactly where it has a link."""
    chosen = entry.get("regions") or entry.get("sources")
    return tuple(chosen) if chosen else AREAS[entry.get("area", "All Pakistan")][1]


def applies(entry, region):
    return not region or region in regions(entry)


def area_label(entry):
    """The area in English and Urdu, such as "Punjab, Sindh and Balochistan"."""
    if "area" in entry:
        return entry["area"], AREAS[entry["area"]][0]
    where = [REGIONS[r] for r in REGIONS if r in regions(entry)]
    if len(where) == len(REGIONS):
        return "All Pakistan", AREAS["All Pakistan"][0]
    names = list(zip(*where))
    return tuple(comma.join(n[:-1]) + (word if n[1:] else "") + n[-1]
                 for n, comma, word in zip(names, (", ", "، "), (" and ", " اور ")))


def _area(entry):
    if "area" in entry and entry["area"] not in AREAS:
        raise ValueError(f"{entry['area']!r} is not in AREAS")
    if not set(regions(entry)) <= set(REGIONS):
        raise ValueError(f"regions must be from {', '.join(REGIONS)}")


def _need(entry, *names):
    for name in names:
        if not str(entry.get(name) or "").strip():
            raise ValueError(f"{name} is missing")


def check_office(o):
    tests = [lambda: _need(o, "id", "name_en", "name_ur", "does_en", "does_ur",
                           "complain_en", "complain_ur"),
             lambda: _area(o), lambda: _date(o["checked"]), lambda: _official(o["source"]),
             lambda: _official(o["website"])]
    tests += [lambda p=p: dial(p) for p in o.get("phones", [])]
    if not set(o.get("phone_labels", {})) <= set(o.get("phones", [])):
        tests.append(lambda: _need({}, "phones for every label"))
    if o.get("complain_link"):
        tests.append(lambda: _official(o["complain_link"]))
    return _collect(o, tests)


def step_runs(steps):
    """Group steps one after another that are each for some areas only: [[1], [2, 3, 4], [5]]."""
    runs = []
    for step in steps:
        local = set(regions(step)) != set(EVERYWHERE)
        if local and runs and runs[-1][1]:
            runs[-1][0].append(step)
        else:
            runs.append(([step], local))
    return [run for run, _ in runs]


def check_guide(g, office_ids):
    tests = [lambda: _need(g, "id", "title_en", "title_ur", "words"), lambda: _area(g),
             lambda: _date(g["checked"])]
    if not g.get("steps"):
        tests.append(lambda: _need(g, "steps"))
    for step in g.get("steps", []):
        tests += [lambda s=step: _need(s, "en", "ur", "source"), lambda s=step: _area(s)]
        # A step from any other website must be marked, so the page can say so.
        if step.get("confirmed", True) and not step.get("read_on"):
            tests.append(lambda s=step: _official(s["source"]))
    # Ask gives this sentence when it does not know the person's area.
    tests += [lambda run=run: _need(run[0], "general") for run in step_runs(g.get("steps", [])) if len(run) > 1]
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
    tests = [lambda: _need(f, "id", "title", "text", "words"), lambda: _area(f), lambda: _date(f["checked"]),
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

    test(need, "id", "name_en", "name_ur", "checked")
    if entry.get("checked"):
        test(_date, entry["checked"])
    if not hospital:
        test(need, "phone", "for_en", "for_ur")
        test(lambda: dial(entry["phone"]))
        test(lambda: _area(entry))
        test(lambda: [_link(url) for url in sources(entry).values()])
        if entry.get("status") != "official":
            problems.append(f"{entry.get('id')}: a helpline needs an official source")
        return problems

    test(need, "kind", "city_en", "city_ur")
    if entry.get("kind") not in KINDS:
        problems.append(f"{entry['id']}: kind must be one of {', '.join(KINDS)}")
    here = entry.get("regions") or ["?"]
    if not set(here) <= set(REGIONS):
        problems.append(f"{entry['id']}: regions must be from {', '.join(REGIONS)}")
    elif entry.get("lat") is not None or entry.get("lon") is not None or entry.get("map_source"):
        lat, lon, box = entry.get("lat"), entry.get("lon"), BOXES[here[0]]
        if not (isinstance(lat, float) and isinstance(lon, float)
                and box[0] < lat < box[1] and box[2] < lon < box[3]):
            problems.append(f"{entry['id']}: the location is outside {REGIONS[here[0]][0]}")
        test(lambda: _link(entry["map_source"]))
    elif entry.get("phone_status") not in CONFIRMED:
        problems.append(f"{entry['id']}: with no location it needs a confirmed phone number")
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
