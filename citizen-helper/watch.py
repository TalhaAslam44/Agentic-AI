"""Weekly check: are our phone numbers, fees and days still on their official pages? No AI.

  python watch.py             check every page (under a minute) and mark what is outdated
  python watch.py --dry-run   only show the report, and change nothing

Something is marked as outdated only if an earlier check found it on its page and two looks
today, ten seconds apart, did not. It is never corrected here: a person reads the page first.
The mark goes away by itself when the page shows it again, or when the data is corrected.
"""

import argparse
import json
import re
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, timedelta
from html.parser import HTMLParser
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from urllib.robotparser import RobotFileParser

import build
from records import FLAGS, HERE, STALE_DAYS, is_official, load, load_facts, load_flags, load_help, sources
from search import hide_phones, phone_names, plain

STATE = HERE / "results" / "watch.json"         # what earlier checks saw, kept on this computer
REPORT = HERE / "results" / "weekly-check.txt"
AGENT = "citizen-helper-check/1.0 (student project)"
WAIT = 15           # seconds for one page
PAUSE = 0.5         # seconds between two pages of the same website
SECOND_LOOK = 10    # seconds before looking again at something missing
MOST = 8_000_000    # bytes read from one page
REFUSED = "refuses programs"
SOON = 14           # days of warning before a date passes


# --- what must be on which page ---------------------------------------------------------

@dataclass
class Need:
    value: str          # a phone number, another number, or "page": the page must exist
    urls: list          # finding it on one of these is enough
    phone: bool = False


def needs(contacts, hospitals, offices, guides, facts):
    """Return {"office:nadra:phone:1777": Need, ...} for everything a page can confirm."""
    found = {}
    names = phone_names(contacts, offices)

    def pages(key, *urls):
        for url in filter(None, urls):
            found.setdefault(f"{key}:page", Need("page", [url]))

    def numbers(key, text, url):
        pages(key, url)
        # Phone numbers are checked on their own. One digit would be found on almost any page.
        for n in dict.fromkeys(re.findall(r"\d{2,}", plain(hide_phones(text, names)[0]))):
            found[f"{key}:{n}"] = Need(n, [url])

    for c in contacts:
        # A number that several regions share is checked in each region.
        for region, url in sources(c).items():
            found[f"helpline:{c['id']}:{region or 'phone'}:{c['phone']}"] = Need(c["phone"], [url], phone=True)
    for h in hospitals:
        if h["phone"] and h["phone_status"] == "official":
            found[f"hospital:{h['id']}:phone:{h['phone']}"] = Need(h["phone"], [h["phone_source"]], phone=True)
        if h["emergency_status"] == "official":
            pages(f"hospital:{h['id']}:emergency", h["emergency_source"])
    for o in offices:
        for phone in o["phones"]:
            found[f"office:{o['id']}:phone:{phone}"] = Need(
                phone, list(dict.fromkeys([o["source"], o["website"]])), phone=True)
        pages(f"office:{o['id']}:website", o["website"])
        pages(f"office:{o['id']}:complain", o.get("complain_link"))
    for g in guides:
        for n, step in enumerate(g["steps"], 1):
            numbers(f"guide:{g['id']}:step-{n}", step["en"], step["source"])
        for part in ("bring", "cost"):
            if g[part]:
                numbers(f"guide:{g['id']}:{part}", " ".join(x["en"] for x in g[part]), g[f"{part}_source"])
    for f in facts:
        numbers(f"fact:{f['id']}:text", f["text"], f["source"])
    return found


# --- reading the pages --------------------------------------------------------------------

@dataclass
class Page:
    problem: str = ""           # why it could not be read. Empty when it was
    gone: bool = False          # the website says this page does not exist
    lines: list = field(default_factory=list)
    raw: str = ""


class _Text(HTMLParser):
    HIDDEN = ("script", "style", "noscript", "template")

    def __init__(self):
        super().__init__()
        self.lines, self.hidden = [], 0

    def handle_starttag(self, tag, attrs):
        self.hidden += tag in self.HIDDEN

    def handle_endtag(self, tag):
        if tag in self.HIDDEN and self.hidden:
            self.hidden -= 1

    def handle_data(self, data):
        if not self.hidden and data.strip():
            self.lines.append(" ".join(data.split()))


def text_lines(html):
    parser = _Text()
    parser.feed(html)
    parser.close()
    return parser.lines


def _get(url):
    with urlopen(Request(url, headers={"User-Agent": AGENT}), timeout=WAIT) as reply:
        body = reply.read(MOST)
        text = body.decode(reply.headers.get_content_charset() or "utf-8", "replace")
        return reply.headers.get_content_type(), text, reply.geturl()


_NOT_FOUND = re.compile(r"not-?_?found|/404|error404", re.I)


def read_page(url):
    try:
        kind, body, final = _get(url)
    except HTTPError as error:
        error.close()
        if error.code in (404, 410):
            return Page(gone=True)
        return Page(REFUSED if error.code in (401, 403, 429) else f"answered with error {error.code}")
    except (OSError, ValueError, LookupError) as error:  # no internet, too slow, bad certificate
        return Page(f"could not be opened ({str(error)[:80]})")
    if _NOT_FOUND.search(urlsplit(final).path) and not _NOT_FOUND.search(urlsplit(url).path):
        return Page(gone=True)  # some websites send "not found" pages without the 404 that should go with them
    if kind != "text/html":
        return Page(f"is a {kind.split('/')[-1]} file")
    return Page(lines=text_lines(body), raw=body)


def robots(url):
    """The website's own rules for programs. No rules file means everything is allowed."""
    site = urlsplit(url)
    try:
        text = _get(f"{site.scheme}://{site.netloc}/robots.txt")[1]
    except (OSError, ValueError, LookupError) as error:
        if isinstance(error, HTTPError):
            error.close()
        text = ""  # none, or the website is down, which reading the page will show
    rules = RobotFileParser()
    rules.parse(text.splitlines())
    return rules


def read_website(urls):
    """Read the pages of one website, one at a time, so that it is never loaded heavily."""
    rules, pages = robots(urls[0]), {}
    for url in urls:
        refused = next((p for p in pages.values() if p.problem == REFUSED), None)
        if refused:
            pages[url] = refused
        elif not rules.can_fetch(AGENT, url):
            pages[url] = Page("asks programs not to read it")
        else:
            time.sleep(PAUSE)
            pages[url] = read_page(url)
    return pages


def read_all(urls):
    websites = defaultdict(list)
    for url in dict.fromkeys(urls):
        websites[urlsplit(url).netloc].append(url)
    with ThreadPoolExecutor(10) as pool:
        return {url: page for pages in pool.map(read_website, websites.values()) for url, page in pages.items()}


# --- comparing ----------------------------------------------------------------------------

def _joined(text):
    return re.sub(r"(?<=\d)[\s()+.\-\u2010-\u2015]+(?=\d)", "", text)


def on_page(need, page):
    if need.value == "page":
        return True
    text = plain("\n".join(page.lines))
    digits = re.sub(r"\D", "", need.value)
    if need.phone and len(digits) > 5:
        # "051-9261170" may be written "+92 51 9261170", or be inside a call link.
        core = digits.lstrip("0")
        return core in _joined(text) or core in _joined(page.raw)
    return bool(re.search(rf"(?<!\d){digits}(?!\d)", text))


def look(need, pages):
    """found, missing or unknown."""
    seen = [pages[url] for url in need.urls]
    if any(not p.gone and not p.problem and on_page(need, p) for p in seen):
        return "found"
    if need.value == "page" and any("file" in p.problem for p in seen):
        return "found"
    return "unknown" if any(p.problem for p in seen) else "missing"


def drop_empty(pages, state):
    """A page that suddenly lost most of its text is probably broken, so nothing is marked today.

    The new size is remembered, so if it is still short next week, it counts.
    """
    for url, page in pages.items():
        before = state["pages"].get(url, {}).get("size", 0)
        if page.lines and before and sum(map(len, page.lines)) < before * 0.3:
            pages[url] = Page("lost most of its text and may be broken today", lines=page.lines)


@dataclass
class Result:
    flags: dict     # key -> the day it was first missing
    new: list
    back: list
    by_hand: list   # never found by this program, so a person has to look
    unknown: dict   # why a page could not be read -> keys


def compare(wanted, pages, state, flags, today):
    """Decide what is outdated, and remember in `state` what was found today."""
    result = Result({}, [], [], [], defaultdict(list))
    for key, need in wanted.items():
        answer = look(need, pages)
        if answer == "found":
            state["seen"][key] = today
            if key in flags:
                result.back.append(key)
        elif key in flags:
            result.flags[key] = flags[key]
        elif answer == "unknown":
            result.unknown[next(pages[u].problem for u in need.urls if pages[u].problem)].append(key)
        elif key in state["seen"]:
            result.flags[key] = today
            result.new.append(key)
        else:
            result.by_hand.append(key)
    return result


_RULE = re.compile(plain(r"\d.*(\brs\b|pkr|rupee|fee|\bdays?\b|\bhours?\b|روپ|فیس|\bدن\b)"
                         r"|(\brs\b|pkr|rupee|fee|\bdays?\b|\bhours?\b|روپ|فیس|\bدن\b).*\d"))


def changed_rules(url, page, state):
    """Lines about money or time that are new or gone since the last check."""
    before = state["pages"].get(url, {}).get("rules")
    now = sorted({line for line in page.lines if len(line) < 400 and _RULE.search(plain(line))})
    if before is None or before == now:
        return [], [], now
    return sorted(set(before) - set(now)), sorted(set(now) - set(before)), now


# --- the report -----------------------------------------------------------------------------

def old_entries(entries, facts, today):
    """Entries whose check is old, or whose last day is near."""
    found = []
    for e in entries:
        left = STALE_DAYS - (today - date.fromisoformat(e["checked"])).days
        if left <= SOON:
            found.append(f"{e['id']}: checked on {e['checked']}, " + ("too old now" if left < 0 else f"old in {left} days"))
    for f in facts:
        if f.get("until") and date.fromisoformat(f["until"]) <= today + timedelta(SOON):
            found.append(f"{f['id']}: true until {f['until']}")
    return found


def write_report(result, wanted, changes, old, today):
    def section(title, rows):
        return [f"\n{title}"] + [f"  {row}" for row in rows] if rows else []

    def where(keys):
        return [f"{key}   {' or '.join(wanted[key].urls)}" for key in keys]

    unknown = sum(map(len, result.unknown.values()))
    found = len(wanted) - len(result.flags) - unknown - len(result.by_hand)
    lines = [f"Weekly check, {today}: {found} of {len(wanted)} details found on their pages."]
    lines += section("OUTDATED, now marked on the site. Read the page, then correct data/:", where(result.new))
    lines += section("Still outdated from an earlier check:", where(k for k in result.flags if k not in result.new))
    lines += section("Back on the page, so the mark was removed:", result.back)
    for url, (gone, new) in changes.items():
        lines += section(f"Lines about money or time changed on {url}:",
                         [f"- {x[:200]}" for x in gone[:5]] + [f"+ {x[:200]}" for x in new[:5]])
    lines += section("Old, or old soon:", old)
    lines += section("This program has never found these. Look at the page yourself:", where(result.by_hand))
    for why, keys in result.unknown.items():
        links = dict.fromkeys(u for k in keys for u in wanted[k].urls)
        lines += section(f"Not checked ({len(keys)}), because the page {why}. Open it yourself:", links)
    return "\n".join(lines) + "\n"


def is_due(today=None):
    """Has it been a week since the last check?"""
    day = json.loads(STATE.read_text(encoding="utf-8")).get("day") if STATE.exists() else None
    return not day or (today or date.today()) - date.fromisoformat(day) >= timedelta(7)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="show the report and change nothing")
    options = parser.parse_args()
    contacts, hospitals = load()
    offices, guides = load_help()
    facts = load_facts([o["id"] for o in offices])
    today = date.today()
    wanted = needs(contacts, hospitals, offices, guides,
                   [f for f in facts if f.get("until", today.isoformat()) >= today.isoformat()])
    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {"seen": {}, "pages": {}}
    flags = load_flags()

    print("Reading the official pages. This takes under a minute.", flush=True)
    pages = read_all(url for need in wanted.values() for url in need.urls)
    if all(p.problem for p in pages.values()):
        raise SystemExit("No page could be opened. Check your internet and try again.")
    drop_empty(pages, state)
    again = [url for key, need in wanted.items() if key in state["seen"] and key not in flags
             and look(need, pages) == "missing" for url in need.urls]
    if again:
        time.sleep(SECOND_LOOK)
        pages |= read_all(again)
        drop_empty(pages, state)
    result = compare(wanted, pages, state, flags, today.isoformat())

    changes = {}
    for url in {url for key, need in wanted.items() if key.startswith(("guide:", "fact:")) for url in need.urls}:
        # A news website changes all day, so only official pages are compared line by line.
        if pages[url].lines and not pages[url].problem and is_official(url):
            gone, new, now = changed_rules(url, pages[url], state)
            if gone or new:
                changes[url] = gone, new
            state["pages"].setdefault(url, {})["rules"] = now
    for url, page in pages.items():
        if page.lines:
            state["pages"].setdefault(url, {})["size"] = sum(map(len, page.lines))
    state["day"] = today.isoformat()
    state["seen"] = {k: v for k, v in state["seen"].items() if k in wanted}  # forget corrected details

    report = write_report(result, wanted, changes, old_entries(contacts + hospitals + offices + guides + facts,
                                                               facts, today), today)
    print("\n" + report)
    if not options.dry_run:
        STATE.parent.mkdir(exist_ok=True)
        STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
        REPORT.write_text(report, encoding="utf-8")
        if result.flags != flags:
            FLAGS.write_text(json.dumps(result.flags, indent=2) + "\n", encoding="utf-8", newline="\n")
            build.build(contacts, hospitals, offices, guides)
            print("The site was updated. If server.py is running, stop it and start it again.")
    return 1 if result.flags else 0


if __name__ == "__main__":
    sys.exit(main())
