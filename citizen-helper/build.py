"""Build the website into the site folder.

  python build.py            test version: shows everything, marks what isn't confirmed
  python build.py --public   version for other people: leaves out anything unconfirmed

The numbers are written straight into the page, so calling works even if the
script, the map or the internet does not.
"""

import argparse
import hashlib
import html
import json
import shutil
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from records import HERE, STALE_DAYS, dial, emergency_ok, load, phone_ok, public_view

WEB, SITE = HERE / "web", HERE / "site"
MIN_PUBLIC_HOSPITALS = 10

TEXT = {
    "title": ("Emergency help", "ہنگامی مدد"),
    "update": ("The numbers have been updated.", "نمبر اپ ڈیٹ ہو گئے ہیں۔"),
    "refresh": ("Refresh", "تازہ کریں"),
    "call_title": ("Call now", "ابھی کال کریں"),
    "say_title": ("What to say", "کیا بتانا ہے"),
    "hospital_title": ("Hospitals", "ہسپتال"),
    "hospital_note": ("If someone can't be moved safely, call 1122 first.",
                      "اگر مریض کو لے جانا محفوظ نہ ہو تو پہلے 1122 پر کال کریں۔"),
    "locate": ("Find the nearest", "قریب ترین تلاش کریں"),
    "show_map": ("Map", "نقشہ"),
    "special_title": ("Heart and eye hospitals", "دل اور آنکھوں کے ہسپتال"),
    "special_note": ("For heart or eye problems only.", "صرف دل یا آنکھوں کے مسائل کے لیے۔"),
    "more_title": ("Other helplines", "دیگر ہیلپ لائنز"),
    "unofficial": ("This is a student project, not a government website. In danger, don't wait: call 15 or 1122.",
                   "یہ ایک طالب علم کا منصوبہ ہے، سرکاری ویب سائٹ نہیں۔ خطرے میں انتظار نہ کریں: 15 یا 1122 پر کال کریں۔"),
    "privacy": ("Your location is used only on your phone and is not saved. If you open the map, "
                "OpenStreetMap can see which area you are viewing.",
                "آپ کا مقام صرف آپ کے فون پر استعمال ہوتا ہے اور محفوظ نہیں کیا جاتا۔ نقشہ کھولنے پر "
                "اوپن اسٹریٹ میپ دیکھ سکتا ہے کہ آپ کون سا علاقہ دیکھ رہے ہیں۔"),
}
SAY = [("Where you are: sector, street and a nearby landmark", "آپ کہاں ہیں: سیکٹر، گلی اور قریبی مشہور جگہ"),
       ("What happened, and how many people are hurt", "کیا ہوا، اور کتنے لوگ زخمی ہیں"),
       ("Your phone number", "آپ کا فون نمبر"),
       ("Stay on the line until they tell you to hang up", "جب تک وہ نہ کہیں، فون بند نہ کریں")]
MESSAGES = {
    "stale": ("This check is old. Confirm before relying on it.", "یہ جانچ پرانی ہے۔ بھروسہ کرنے سے پہلے تصدیق کریں۔"),
    "sorted": ("Nearest first. Distances are in a straight line, so the road is longer.",
               "قریب ترین پہلے۔ فاصلہ سیدھی لکیر میں ہے، سڑک کا راستہ زیادہ ہو گا۔"),
    "far": ("You seem to be outside Islamabad and Rawalpindi. This page covers only these two cities. Call 1122 or 15.",
            "لگتا ہے آپ اسلام آباد اور راولپنڈی سے باہر ہیں۔ یہ صفحہ صرف ان دو شہروں کے لیے ہے۔ 1122 یا 15 پر کال کریں۔"),
    "finding": ("Finding you…", "آپ کا مقام تلاش کیا جا رہا ہے…"),
    "no-location": ("Your location isn't available. The list below still works.",
                    "آپ کا مقام معلوم نہیں ہو سکا۔ نیچے دی گئی فہرست پھر بھی کام کرتی ہے۔"),
    "no-map": ("The map needs internet. Calling still works.", "نقشے کے لیے انٹرنیٹ چاہیے۔ کال پھر بھی ہو سکتی ہے۔"),
}
AREAS = {"Islamabad": "اسلام آباد", "Rawalpindi": "راولپنڈی", "All Pakistan": "پورا پاکستان",
         "Islamabad and Rawalpindi": "اسلام آباد اور راولپنڈی",
         "Motorways and national highways": "موٹرویز اور قومی شاہراہیں"}
MONTHS_UR = ("جنوری فروری مارچ اپریل مئی جون جولائی اگست ستمبر اکتوبر نومبر دسمبر").split()

E = html.escape


def both(english, urdu, raw=False):
    """The same words in English and Urdu. The page shows one of them."""
    if not raw:
        english, urdu = E(english), E(urdu)
    return (f'<span class="t" lang="en" dir="ltr">{english}</span>'
            f'<span class="t" lang="ur" dir="rtl">{urdu}</span>')


def day(iso):
    d = date.fromisoformat(iso)
    return f"{d.day} {d:%B %Y}", f"{d.day} {MONTHS_UR[d.month - 1]} {d.year}"


def source(url):
    return f'<a href="{E(url)}" target="_blank" rel="noopener">{E(urlsplit(url).netloc.removeprefix("www."))}</a>'


def checked(entry, english, urdu, bad=False):
    return (f'<p class="mark{" bad" if bad else ""}" data-checked="{E(entry["checked"])}" '
            f'data-stale="{STALE_DAYS}">{both(english, urdu, raw=True)}</p>')


def helpline_mark(c):
    en, ur = day(c["checked"])
    return checked(c, f"Checked on {source(c['source'])}, {en}", f"{source(c['source'])} پر جانچا گیا، {ur}")


def main_call(c):
    card = (f'<a class="call" href="tel:{dial(c["phone"])}"><b>{both(c["name_en"], c["name_ur"])}</b>'
            f'<span class="number">{E(c["phone"])}</span>'
            f'<span class="for">{both(c["for_en"], c["for_ur"])}</span></a>')
    if c.get("note_en"):
        card += f'<p class="note">{both(c["note_en"], c["note_ur"])}</p>'
    return card


def more_call(c):
    return (f'<li><b>{both(c["name_en"], c["name_ur"])}</b>'
            f'<div class="soft">{both(c["for_en"], c["for_ur"])}</div>'
            f'<div class="soft">{both(c["area"], AREAS[c["area"]])}</div>'
            f'<div class="actions"><a class="tel" href="tel:{dial(c["phone"])}">{E(c["phone"])}</a></div>'
            f'{helpline_mark(c)}</li>')


def hospital(h):
    # Only the hospital's position goes to Google Maps, never the visitor's.
    way = f'https://www.google.com/maps/dir/?api=1&amp;destination={h["lat"]},{h["lon"]}'
    actions = f'<a href="{way}" target="_blank" rel="noopener">{both("Directions", "راستہ")}</a>'
    if h["phone"]:
        actions = f'<a class="tel" href="tel:{dial(h["phone"])}">{E(h["phone"])}</a>' + actions
    en, ur = day(h["checked"])
    marks = []
    if h["phone"] and h["phone_status"] == "official":
        marks.append(checked(h, f"Number from {source(h['phone_source'])}, {en}",
                             f"نمبر {source(h['phone_source'])} سے، {ur}"))
    elif h["phone"] and h["phone_status"] == "called":
        marks.append(checked(h, f"Number confirmed by phone, {en}", f"نمبر کی فون پر تصدیق ہوئی، {ur}"))
    elif h["phone"]:
        marks.append(checked(h, f"Number not confirmed. From {source(h['phone_source'])}",
                             f"نمبر کی تصدیق نہیں ہوئی۔ {source(h['phone_source'])} سے", bad=True))
    else:
        marks.append(checked(h, "No confirmed number", "کوئی تصدیق شدہ نمبر نہیں", bad=True))
    if not emergency_ok(h):
        marks.append(checked(h, "Emergency department not confirmed", "ایمرجنسی کی تصدیق نہیں ہوئی", bad=True))
    return (f'<li data-id="{E(h["id"])}" data-lat="{h["lat"]}" data-lon="{h["lon"]}"><div class="row">'
            f'<b>{both(h["name_en"], h["name_ur"])}</b><span class="km"></span></div>'
            f'<div class="soft">{both(h["address"] + ", " + h["area"], h["address"] + "، " + AREAS[h["area"]])}</div>'
            f'<div class="actions">{actions}</div>{"".join(marks)}</li>')


def page(contacts, hospitals, public):
    parts = {name: both(*words) for name, words in TEXT.items()}
    parts["banner"] = "" if public else '<p class="banner">' + both(
        "Test version. Some hospital details are not confirmed yet, so don't share this page.",
        "آزمائشی ورژن۔ کچھ ہسپتالوں کی معلومات کی تصدیق باقی ہے، اس لیے یہ صفحہ آگے نہ بھیجیں۔") + "</p>"
    parts["say_steps"] = "".join(f"<li>{both(*s)}</li>" for s in SAY)
    parts["main_calls"] = "".join(main_call(c) for c in contacts if c["main"])
    parts["more_calls"] = "".join(more_call(c) for c in contacts if not c["main"])
    parts["general"] = "".join(hospital(h) for h in hospitals if h["kind"] == "general")
    parts["special"] = "".join(hospital(h) for h in hospitals if h["kind"] != "general")
    parts["messages"] = "".join(f'<p data-message="{k}">{both(*v)}</p>' for k, v in MESSAGES.items())
    osm = '<a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>'
    parts["credit"] = both(f"Hospital locations: {osm} contributors (ODbL).",
                           f"ہسپتالوں کے مقامات: {osm} (ODbL)۔", raw=True)
    result = (WEB / "index.template.html").read_text(encoding="utf-8")
    for name, value in parts.items():
        result = result.replace("{{" + name + "}}", value)
    if "{{" in result:
        raise SystemExit("A placeholder in index.template.html was not filled")
    return result


def problems_for_public(contacts, hospitals):
    shown = public_view(hospitals)
    problems = []
    if len(shown) < MIN_PUBLIC_HOSPITALS:
        problems.append(f"only {len(shown)} hospitals have a confirmed emergency department "
                        f"(needs {MIN_PUBLIC_HOSPITALS})")
    for entry in contacts + shown:
        age = (date.today() - date.fromisoformat(entry["checked"])).days
        if age > STALE_DAYS:
            problems.append(f"{entry['id']} was last checked {age} days ago")
    return problems


def build(contacts, hospitals, public=False, site=SITE):
    if public:
        problems = problems_for_public(contacts, hospitals)
        if problems:
            raise SystemExit("Not ready for other people yet:\n  " + "\n  ".join(problems)
                             + "\nRun python checklist.py to see which hospitals to call.")
        hospitals = public_view(hospitals)
    site = Path(site)
    if site.exists():
        shutil.rmtree(site)
    shutil.copytree(WEB, site, ignore=shutil.ignore_patterns("*.template.*"))
    (site / "index.html").write_text(page(contacts, hospitals, public), encoding="utf-8", newline="\n")
    files = sorted(p.relative_to(site).as_posix() for p in site.rglob("*") if p.is_file())
    version = hashlib.sha256(b"".join(f.encode() + (site / f).read_bytes() for f in files)).hexdigest()[:12]
    worker = (WEB / "sw.template.js").read_text(encoding="utf-8")
    worker = worker.replace("{{version}}", version).replace("{{files}}", json.dumps(["./", *files]))
    (site / "sw.js").write_text(worker, encoding="utf-8", newline="\n")
    return version


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--public", action="store_true", help="leave out anything unconfirmed")
    options = parser.parse_args()
    contacts, hospitals = load()
    version = build(contacts, hospitals, options.public)
    confirmed = sum(phone_ok(h) and emergency_ok(h) for h in hospitals)
    print(f"Built version {version}. {len(contacts)} helplines, "
          f"{confirmed} of {len(hospitals)} hospitals fully confirmed.")
    print("Open it: python -m http.server 8780 --bind 127.0.0.1 -d site   then http://127.0.0.1:8780")
