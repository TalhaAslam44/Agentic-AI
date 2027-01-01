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

from records import (EVERYWHERE, HERE, REGIONS, STALE_DAYS, area_label, dial, emergency_ok, flagged, guide_ok,
                     load, load_flags, load_help, phone_ok, public_view, recheck, regions, sources)

WEB, SITE = HERE / "web", HERE / "site"
MIN_PUBLIC_HOSPITALS = 10  # in Islamabad and Rawalpindi, the first two cities

TEXT = {
    "update": ("The numbers have been updated.", "نمبر اپ ڈیٹ ہو گئے ہیں۔"),
    "refresh": ("Refresh", "تازہ کریں"),
    "call_title": ("Call now", "ابھی کال کریں"),
    "say_title": ("What to say", "کیا بتانا ہے"),
    "hospital_title": ("Hospitals", "ہسپتال"),
    "hospital_note": ("If someone can't be moved safely, call 1122 first.",
                      "اگر مریض کو لے جانا محفوظ نہ ہو تو پہلے 1122 پر کال کریں۔"),
    "locate": ("Find the nearest", "قریب ترین تلاش کریں"),
    "show_map": ("Map", "نقشہ"),
    "special_title": ("Heart, eye and children's hospitals", "دل، آنکھوں اور بچوں کے ہسپتال"),
    "special_note": ("Each one treats only what its label says.", "ہر ہسپتال صرف وہی علاج کرتا ہے جو اس پر لکھا ہے۔"),
    "more_title": ("Other helplines", "دیگر ہیلپ لائنز"),
    "unofficial": ("This is a student project, not a government website. Rules and fees change, so check the "
                   "linked page before you pay or travel. In danger, call 15 or 1122.",
                   "یہ ایک طالب علم کا منصوبہ ہے، سرکاری ویب سائٹ نہیں۔ قواعد اور فیس بدلتے رہتے ہیں، اس لیے "
                   "ادائیگی یا سفر سے پہلے دیا گیا لنک دیکھیں۔ خطرے میں 15 یا 1122 پر کال کریں۔"),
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
    "far": ("No hospital on our list is within 60 km of you, but there may be others nearby. Call 1122 or 15.",
            "ہماری فہرست کا کوئی ہسپتال آپ سے 60 کلومیٹر کے اندر نہیں، لیکن قریب اور ہسپتال ہو سکتے ہیں۔ 1122 یا 15 پر کال کریں۔"),
    "unplaced": ("The hospitals at the end have no distance, because we don't know their exact place. One may be nearer.",
                 "آخر میں دیے گئے ہسپتالوں کا فاصلہ نہیں لکھا، کیونکہ ہمیں ان کی صحیح جگہ معلوم نہیں۔ ان میں سے کوئی زیادہ قریب ہو سکتا ہے۔"),
    "finding": ("Finding you…", "آپ کا مقام تلاش کیا جا رہا ہے…"),
    "no-location": ("Your location isn't available. The list below still works.",
                    "آپ کا مقام معلوم نہیں ہو سکا۔ نیچے دی گئی فہرست پھر بھی کام کرتی ہے۔"),
    "no-map": ("The map needs internet. Calling still works.", "نقشے کے لیے انٹرنیٹ چاہیے۔ کال پھر بھی ہو سکتی ہے۔"),
}
MONTHS_UR = ("جنوری فروری مارچ اپریل مئی جون جولائی اگست ستمبر اکتوبر نومبر دسمبر").split()

KINDS = {"heart": ("Heart hospital", "دل کا ہسپتال"), "eye": ("Eye hospital", "آنکھوں کا ہسپتال"),
         "children": ("Children's hospital", "بچوں کا ہسپتال")}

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


def only_in(entry):
    """Lets the area picker hide what does not apply. Nothing is written for entries that apply everywhere."""
    where = entry if isinstance(entry, tuple) else regions(entry)
    return "" if set(where) == set(EVERYWHERE) else f' data-areas="{" ".join(where)}"'


def source(url):
    return f'<a href="{E(url)}" target="_blank" rel="noopener">{E(urlsplit(url).netloc.removeprefix("www."))}</a>'


def checked(entry, english, urdu, bad=False):
    return (f'<p class="mark{" bad" if bad else ""}" data-checked="{E(entry["checked"])}" '
            f'data-stale="{STALE_DAYS}">{both(english, urdu, raw=True)}</p>')


def helpline_mark(c):
    en, ur = day(c["checked"])
    links = " ".join(f'<span{only_in((region,))}>{source(url)}</span>' if region else source(url)
                     for region, url in sources(c).items())
    return checked(c, f"Checked on {links}, {en}", f"{links} پر جانچا گیا، {ur}")


def outdated(entry):
    """A warning for each phone number the weekly check no longer finds."""
    return "".join(
        f'<p class="mark bad">{both(f"{p} is no longer on the official page, so it may have changed.", f"{p} اب سرکاری صفحے پر نہیں ہے، اس لیے ہو سکتا ہے بدل گیا ہو۔")}</p>'
        for p in entry.get("outdated", []))


def main_call(c):
    # Never marked as outdated: a website that was redesigned must not make anyone hesitate
    # to call 15 or 1122. watch.py reports it to us instead.
    card = (f'<a class="call" href="tel:{dial(c["phone"])}"><b>{both(c["name_en"], c["name_ur"])}</b>'
            f'<span class="number">{E(c["phone"])}</span>'
            f'<span class="for">{both(c["for_en"], c["for_ur"])}</span></a>')
    if c.get("note_en"):
        card += f'<p class="note">{both(c["note_en"], c["note_ur"])}</p>'
    return card


def more_call(c):
    return (f'<li data-helpline="{E(c["id"])}"{only_in(c)}><b>{both(c["name_en"], c["name_ur"])}</b>'
            f'<div class="soft">{both(c["for_en"], c["for_ur"])}</div>'
            f'<div class="soft">{both(*area_label(c))}</div>'
            f'<div class="actions"><a class="tel" href="tel:{dial(c["phone"])}">{E(c["phone"])}</a></div>'
            f'{outdated(c)}{helpline_mark(c)}</li>')


def hospital(h):
    actions = ""
    if h["lat"]:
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
    place = ((h["address"] + ", " if h["address"] else "") + h["city_en"],
             (h["address"] + "، " if h["address"] else "") + h["city_ur"])
    if h["kind"] in KINDS:
        place = tuple(f"{kind}. {where}" for kind, where in zip(KINDS[h["kind"]], place))
    return (f'<li data-id="{E(h["id"])}" data-lat="{h["lat"] or ""}" data-lon="{h["lon"] or ""}"{only_in(h)}><div class="row">'
            f'<b>{both(h["name_en"], h["name_ur"])}</b><span class="km"></span></div>'
            f'<div class="soft">{both(*place)}</div>'
            f'<div class="actions">{actions}</div>{"".join(marks)}</li>')


PAGES = (("index.html", "Emergency", "ہنگامی"), ("guides.html", "Guides", "رہنمائی"),
         ("offices.html", "Offices", "دفاتر"))
ASK = ("ask.html", "Ask", "پوچھیں")  # only in the test version, which stays on this computer


ASK_PRIVACY = ("Your question is sent to Google's Gemini, and Google may use it. Don't write names or private "
               "details. CNIC, phone and bank numbers are removed before it is sent. We don't save questions.",
               "آپ کا سوال گوگل جیمنائی کو بھیجا جاتا ہے، اور گوگل اسے استعمال کر سکتا ہے۔ نام یا نجی معلومات نہ لکھیں۔ "
               "شناختی کارڈ، فون اور بینک نمبر بھیجنے سے پہلے ہٹا دیے جاتے ہیں۔ ہم سوال محفوظ نہیں کرتے۔")
URGENT = {
    "medical": (("This sounds like a medical emergency. Call 1122 now.",
                 "یہ طبی ایمرجنسی لگتی ہے۔ ابھی 1122 پر کال کریں۔"), ("rescue", "edhi")),
    "fire": (("This sounds dangerous. Call 1122 now.", "یہ خطرناک لگتا ہے۔ ابھی 1122 پر کال کریں۔"),
             ("rescue", "police")),
    "danger": (("You may be in danger. Call 15 now.", "آپ خطرے میں ہو سکتے ہیں۔ ابھی 15 پر کال کریں۔"),
               ("police", "rescue")),
    "self_harm": (("You matter, and you don't have to face this alone. Call 1122 now, or go to the nearest hospital. "
                   "Stay with someone you trust.",
                   "آپ اہم ہیں، اور آپ اکیلے نہیں ہیں۔ ابھی 1122 پر کال کریں، یا قریبی ہسپتال جائیں۔ "
                   "کسی قابلِ اعتماد شخص کے ساتھ رہیں۔"), ("rescue", "edhi")),
}
EXAMPLES = (("en", "How do I renew my CNIC?"), ("ur", "بچے کا ب فارم کیسے بنتا ہے؟"),
            ("en", "bijli ka bill ghalat aya hai"))


def fill(template, parts):
    text = (WEB / template).read_text(encoding="utf-8")
    for name, value in parts.items():
        text = text.replace("{{" + name + "}}", value)
    if "{{" in text:
        raise SystemExit(f"A placeholder in {template} was not filled")
    return text


def layout(name, heading, about, content, public, extra_style="", extra_script=""):
    """Put a page's content inside the shared header, menu and footer."""
    emergency = name == "index.html"
    parts = {key: both(*TEXT[key]) for key in ("update", "refresh", "unofficial")}
    # Only the emergency page uses a location or a map.
    parts["privacy"] = both(*(
        TEXT["privacy"] if emergency else ASK_PRIVACY if name == "ask.html" else
        ("This page collects nothing about you.", "یہ صفحہ آپ کی کوئی معلومات جمع نہیں کرتا۔")))
    parts["heading"] = both(*heading)
    parts["page_title"], parts["page_about"] = E(f"{heading[0]} | Citizen helper"), E(about)
    menu = PAGES if public else (*PAGES, ASK)
    current = name if name in {file for file, _, _ in menu} else "guides.html"
    parts["nav"] = "".join(
        f'<a href="{file}"{" aria-current=page" if file == current else ""}>{both(en, ur)}</a>'
        for file, en, ur in menu)
    parts["areas"] = ('<option value="">All of Pakistan / پورا پاکستان</option>' + "".join(
        f'<option value="{key}">{E(en)} / {E(ur)}</option>' for key, (en, ur) in REGIONS.items()))
    parts["where_label"] = both("Where are you?", "آپ کہاں ہیں؟")
    parts["danger"] = "" if emergency else (
        f'<div class="danger"><div>{both("In danger? Call", "خطرے میں ہیں؟ کال کریں")}'
        '<a href="tel:15">15</a><a href="tel:1122">1122</a></div></div>')
    # Without the program, the browser shows its saved copy, which looks normal but may be old.
    parts["program"] = "" if public else '<p id="program" class="banner off" role="status" hidden>' + both(
        "The program isn't running on this computer. This is a saved copy, so it may be old, and Ask won't work. "
        "Phone numbers still work. Start server.py and this message will go away.",
        "اس کمپیوٹر پر پروگرام نہیں چل رہا۔ یہ محفوظ کی ہوئی کاپی ہے، اس لیے پرانی ہو سکتی ہے، اور سوال پوچھنا کام نہیں کرے گا۔ "
        "فون نمبر پھر بھی کام کرتے ہیں۔ server.py چلائیں تو یہ پیغام ختم ہو جائے گا۔") + "</p>"
    parts["banner"] = "" if public else '<p class="banner">' + both(
        "Test version. Some details are not confirmed yet, so don't share this page.",
        "آزمائشی ورژن۔ کچھ معلومات کی تصدیق باقی ہے، اس لیے یہ صفحہ آگے نہ بھیجیں۔") + "</p>"
    osm = '<a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>'
    parts["credit"] = both(f"Hospital locations: {osm} contributors (ODbL).",
                           f"ہسپتالوں کے مقامات: {osm} (ODbL)۔", raw=True) if emergency else ""
    parts["messages"] = "".join(f'<p data-message="{k}">{both(*v)}</p>' for k, v in MESSAGES.items())
    parts["extra_style"], parts["extra_script"] = extra_style, extra_script
    parts["content"] = content
    return fill("layout.template.html", parts)


def emergency_page(contacts, hospitals, public):
    parts = {name: both(*words) for name, words in TEXT.items()}
    parts["say_steps"] = "".join(f"<li>{both(*s)}</li>" for s in SAY)
    parts["main_calls"] = "".join(main_call(c) for c in contacts if c["main"])
    parts["more_calls"] = "".join(more_call(c) for c in contacts if not c["main"])
    parts["general"] = "".join(hospital(h) for h in hospitals if h["kind"] == "general")
    parts["special"] = "".join(hospital(h) for h in hospitals if h["kind"] != "general")
    return layout("index.html", ("Emergency help", "ہنگامی مدد"),
                  "Emergency numbers and nearby hospitals across Pakistan. Works offline.",
                  fill("emergency.template.html", parts), public,
                  '<link rel="stylesheet" href="vendor/leaflet/leaflet.css">\n',
                  '<script src="vendor/leaflet/leaflet.js" defer></script>\n<script src="emergency.js" defer></script>\n')


def search_box(english, urdu):
    return (f'<label class="search-label" for="search">{both(english, urdu)}</label>'
            '<input type="search" id="search" autocomplete="off">'
            f'<p id="none" class="soft" role="status" hidden>{both("Nothing matches. Try another word.", "کچھ نہیں ملا۔ کوئی اور لفظ آزمائیں۔")}</p>')


def guides_page(guides, public):
    items = "".join(
        f'<li data-words="{E(g["words"])}"{only_in(g)}><a class="guide" href="guide-{E(g["id"])}.html">'
        f'<b>{both(g["title_en"], g["title_ur"])}</b>'
        f'<span class="soft">{both(*area_label(g))}</span></a></li>' for g in guides)
    content = (search_box("What do you need help with?", "آپ کو کس چیز میں مدد چاہیے؟")
               + f'<ul class="list">{items}</ul>'
               + f'<p class="soft">{both("Not here? Look for the office that handles it.", "یہاں نہیں ہے؟ متعلقہ دفتر تلاش کریں۔")} '
               f'<a href="offices.html">{both("Offices", "دفاتر")}</a></p>')
    return layout("guides.html", ("Step-by-step guides", "قدم بہ قدم رہنمائی"),
                  "Step-by-step help with CNIC, passport, police, bills and complaints in Pakistan.",
                  content, public, extra_script='<script src="search.js" defer></script>\n')


def phone_buttons(phones, labels):
    """Labels say whose number it is, such as the district, when an office lists several."""
    return "".join(f'<a class="tel" href="tel:{dial(p)}">'
                   + (f'<span class="whose">{both(*labels[p])}</span> ' if p in labels else "") + f'<bdi>{E(p)}</bdi></a>'
                   for p in phones)


def outside(url, english, urdu):
    return f'<a href="{E(url)}" target="_blank" rel="noopener">{both(english, urdu)}</a>'


def office_card(o, full):
    links = phone_buttons(o["phones"], o.get("phone_labels", {}))
    if o.get("website"):
        links += outside(o["website"], "Website", "ویب سائٹ")
    if o.get("complain_link"):
        links += outside(o["complain_link"], "Complain online", "آن لائن شکایت")
    text = (f'<b>{both(o["name_en"], o["name_ur"])}</b>'
            f'<div class="soft">{both(o["does_en"], o["does_ur"])}</div>')
    if full:
        text += f'<div class="soft">{both(*area_label(o))}</div>'
    text += f'<p class="mark">{both("Complaints: " + o["complain_en"], "شکایت: " + o["complain_ur"])}</p>'
    text += f'<div class="actions">{links}</div>{outdated(o)}'
    if full:
        text += helpline_mark(o)
    return f'<li class="office" id="{E(o["id"])}" data-words="{E(o["words"])}"{only_in(o)}>{text}</li>'


def offices_page(offices, public):
    content = (search_box("Which office are you looking for?", "آپ کون سا دفتر تلاش کر رہے ہیں؟")
               + f'<ul class="list">{"".join(office_card(o, True) for o in offices)}</ul>')
    return layout("offices.html", ("Government offices", "سرکاری دفاتر"),
                  "Phone numbers, websites and complaint routes for government offices.",
                  content, public, extra_script='<script src="search.js" defer></script>\n')


def lines(entries):
    return "<ul>" + "".join(f'<li>{both(x["en"], x["ur"])}</li>' for x in entries) + "</ul>"


def from_page(url, changed=False):
    if changed:
        return (f'<p class="mark bad">{both(f"This page changed after we checked it. Read it first: {source(url)}", f"ہماری جانچ کے بعد یہ صفحہ بدل گیا ہے۔ پہلے اسے پڑھیں: {source(url)}", raw=True)}</p>')
    return f'<p class="mark">{both(f"From {source(url)}", f"{source(url)} سے", raw=True)}</p>'


def guide_page(g, offices, public):
    content = f'<p class="soft">{both(*area_label(g))}</p>'
    if g["bring"]:
        content += (f'<h2>{both("What you need", "کیا چاہیے")}</h2>'
                    f'<div class="box">{lines(g["bring"])}{from_page(g["bring_source"], g.get("bring_changed"))}</div>')
    steps = ""
    for step in g["steps"]:
        mark = from_page(step["source"], step.get("changed"))
        if not step.get("confirmed", True):
            mark = (f'<p class="mark bad">{both(f"Not confirmed. From {source(step["source"])}", f"تصدیق نہیں ہوئی۔ {source(step["source"])} سے", raw=True)}</p>')
        steps += f'<li{only_in(step)}><div>{both(step["en"], step["ur"])}</div>{mark}</li>'
    content += f'<h2>{both("Steps", "مراحل")}</h2><ol class="steps">{steps}</ol>'
    if g["cost"]:
        content += (f'<h2>{both("Cost", "خرچ")}</h2>'
                    f'<div class="box">{lines(g["cost"])}{from_page(g["cost_source"], g.get("cost_changed"))}</div>')
    by_id = {o["id"]: o for o in offices}
    content += (f'<h2>{both("Who to contact", "کس سے رابطہ کریں")}</h2>'
                f'<ul class="list">{"".join(office_card(by_id[i], False) for i in g["offices"])}</ul>')
    if g.get("note_en"):
        content += f'<p class="note">{both(g["note_en"], g["note_ur"])}</p>'
    en, ur = day(g["checked"])
    content += checked(g, f"Checked on {en}", f"{ur} کو جانچا گیا")
    return layout(f'guide-{g["id"]}.html', (g["title_en"], g["title_ur"]),
                  f'{g["title_en"]}: steps, costs and contacts in Pakistan.', content, public)


def ask_page(contacts, offices):
    """The page's script fills in answers, but every phone number is already here."""
    by_id = {c["id"]: c for c in contacts}
    examples = "".join(f'<button type="button" class="example" dir="auto" lang="{lang}">{E(text)}</button>'
                       for lang, text in EXAMPLES)
    urgent = "".join(
        f'<div data-urgent="{kind}"><p class="urgent">{both(*words)}</p>'
        f'<div class="calls">{"".join(main_call(by_id[i]) for i in calls)}</div></div>'
        for kind, (words, calls) in URGENT.items())
    notes = {
        "ai": ("Written by AI from the checked pages below. It can make mistakes, so read the page before you pay or "
               "travel. This isn't legal advice.",
               "یہ جواب اے آئی نے نیچے دیے گئے جانچے ہوئے صفحات سے لکھا ہے۔ غلطی ہو سکتی ہے، اس لیے ادائیگی یا سفر "
               "سے پہلے صفحہ پڑھیں۔ یہ قانونی مشورہ نہیں۔"),
        "none": ("I don't have checked information about that. The right office may be on the Offices page.",
                 "میرے پاس اس بارے میں جانچی ہوئی معلومات نہیں۔ متعلقہ دفتر دفاتر کے صفحے پر مل سکتا ہے۔"),
        "links": ("I couldn't write an answer that passed its checks. These checked pages may help.",
                  "میں ایسا جواب نہیں لکھ سکا جو جانچ پر پورا اترے۔ یہ جانچے ہوئے صفحات مدد کر سکتے ہیں۔"),
        "removed": ("A private number was removed before your question was sent.",
                    "سوال بھیجنے سے پہلے نجی نمبر ہٹا دیا گیا۔"),
        "warn": ("If someone is in danger now, call 15 or 1122.", "اگر کوئی ابھی خطرے میں ہے تو 15 یا 1122 پر کال کریں۔"),
        "thinking": ("Looking through the checked pages…", "جانچے ہوئے صفحات دیکھے جا رہے ہیں…"),
        "offline": ("Ask needs internet and the program running on this computer. Calling still works.",
                    "سوال پوچھنے کے لیے انٹرنیٹ اور اس کمپیوٹر پر پروگرام چلنا ضروری ہے۔ کال پھر بھی ہو سکتی ہے۔"),
        "area": ("Some offices depend on where you are. Choose your area at the top of this page to see yours.",
                 "کچھ دفاتر آپ کے علاقے پر منحصر ہیں۔ اپنا دفتر دیکھنے کے لیے صفحے کے اوپر اپنا علاقہ چنیں۔"),
        "sources": ("From these pages", "ان صفحات سے"), "contact": ("Who to contact", "کس سے رابطہ کریں"),
        "open": ("Read the steps", "تفصیل دیکھیں"),
    }
    content = (
        f'<form id="ask"><label class="search-label" for="question">{both("Ask in English, Urdu or Roman Urdu", "اردو، انگریزی یا رومن اردو میں پوچھیں")}</label>'
        f'<textarea id="question" rows="3" maxlength="500" dir="auto" required></textarea>'
        f'<button id="send">{both("Ask", "پوچھیں")}</button></form>'
        f'<div class="tools" hidden>{examples}</div>'
        '<div id="answer" aria-live="polite"></div>'
        f'<div id="parts" hidden>{urgent}'
        f'<p><button type="button" id="anyway">{both("Not happening right now? Get an answer", "ابھی کا معاملہ نہیں؟ جواب لیں")}</button></p>'
        f'<p id="nearest"><a href="index.html#hospital-title">{both("Find the nearest hospital", "قریب ترین ہسپتال تلاش کریں")}</a></p>'
        + "".join(f'<p data-note="{k}">{both(*v)}</p>' for k, v in notes.items())
        + f'<ul>{"".join(office_card(o, False) for o in offices)}</ul>'
        + f'<ul>{"".join(more_call(c) for c in contacts)}</ul></div>')
    return layout("ask.html", ("Ask a question", "سوال پوچھیں"), "Ask about government services.",
                  content, False, extra_script='<script src="ask.js" defer></script>\n')


def add_flags(flags, contacts, hospitals, offices, guides):
    """Copies of the entries that know what the weekly check (watch.py) found outdated."""
    contacts = [c | {"outdated": flagged(flags, "helpline", c["id"], "phone")
                     + [f"{c['phone']} ({REGIONS[r][0]})" for r in sources(c) if flagged(flags, "helpline", c["id"], r)]}
                for c in contacts]
    offices = [o | {"outdated": flagged(flags, "office", o["id"], "phone")}
               # A link to a page that no longer exists helps nobody.
               | ({"website": None} if flagged(flags, "office", o["id"], "website") else {})
               | ({"complain_link": None} if flagged(flags, "office", o["id"], "complain") else {}) for o in offices]
    guides = [g | {"steps": [s | {"changed": bool(flagged(flags, "guide", g["id"], f"step-{n}"))}
                             for n, s in enumerate(g["steps"], 1)]}
              | {f"{part}_changed": bool(flagged(flags, "guide", g["id"], part)) for part in ("bring", "cost")}
              for g in guides]
    return contacts, recheck(hospitals, flags), offices, guides


def problems_for_public(contacts, hospitals, offices, guides, flags):
    shown = public_view(hospitals)
    problems = []
    for region, (name, _) in REGIONS.items():
        count, need = sum(region in regions(h) for h in shown), MIN_PUBLIC_HOSPITALS if region == "ict" else 1
        if count < need:
            problems.append(f"{name}: {count} hospitals have a confirmed emergency department (needs {need})")
    for entry in contacts + shown + offices + guides:
        age = (date.today() - date.fromisoformat(entry["checked"])).days
        if age > STALE_DAYS:
            problems.append(f"{entry['id']} was last checked {age} days ago")
    # Hospitals are not listed here: public_view already hides what is unconfirmed.
    problems += [f"{key} is no longer on its official page" for key in flags
                 if key.startswith(("helpline:", "office:", "guide:"))]
    return problems


def build(contacts, hospitals, offices, guides, public=False, site=SITE, flags=None):
    flags = load_flags() if flags is None else flags
    contacts, hospitals, offices, guides = add_flags(flags, contacts, hospitals, offices, guides)
    if public:
        guides = [g for g in guides if guide_ok(g)]
        problems = problems_for_public(contacts, hospitals, offices, guides, flags)
        if problems:
            raise SystemExit("Not ready for other people yet:\n  " + "\n  ".join(problems)
                             + "\nRun python checklist.py to see what is left to check.")
        hospitals = public_view(hospitals)
    site = Path(site)
    if site.exists():
        shutil.rmtree(site)
    left_out = ("*.template.*", "ask.js") if public else ("*.template.*",)
    shutil.copytree(WEB, site, ignore=shutil.ignore_patterns(*left_out))
    pages = {"index.html": emergency_page(contacts, hospitals, public),
             "guides.html": guides_page(guides, public), "offices.html": offices_page(offices, public)}
    pages |= {f"guide-{g['id']}.html": guide_page(g, offices, public) for g in guides}
    if not public:
        pages["ask.html"] = ask_page(contacts, offices)
    for name, text in pages.items():
        (site / name).write_text(text, encoding="utf-8", newline="\n")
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
    offices, guides = load_help()
    version = build(contacts, hospitals, offices, guides, options.public)
    confirmed = sum(phone_ok(h) and emergency_ok(h) for h in hospitals)
    print(f"Built version {version}. {len(contacts)} helplines, "
          f"{confirmed} of {len(hospitals)} hospitals, {len(offices)} offices, "
          f"{sum(map(guide_ok, guides))} of {len(guides)} guides fully confirmed.")
    print("Open it: python server.py   then http://127.0.0.1:8780")
