"""Tests for the weekly check. None of them use the internet."""

import tempfile
import threading
import unittest
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

import build as builder
import watch
from records import load, load_facts, load_help, public_view, recheck
from search import passages
from watch import Need, Page, compare, look, on_page

CONTACTS, HOSPITALS = load()
OFFICES, GUIDES = load_help()
FACTS = load_facts([o["id"] for o in OFFICES])
URL = "https://example.gov.pk"
NEED = {"office:x:phone:1777": Need("1777", [URL], phone=True)}


def page(text, raw=""):
    return Page(lines=[text], raw=raw)


def state(seen=(), pages=None):
    return {"seen": dict.fromkeys(seen, "2026-12-01"), "pages": pages or {}}


class FindingTests(unittest.TestCase):
    def test_phones_are_found_however_they_are_written(self):
        for text in ("051-9261170", "(051) 926 1170", "+92 51 9261170", "0092-51-9261170", "۰۵۱۹۲۶۱۱۷۰"):
            with self.subTest(text):
                self.assertTrue(on_page(Need("051-9261170", [], True), page(f"Call {text} now")))
        self.assertTrue(on_page(Need("051-9261170", [], True), page("Contact", '<a href="tel:+92519261170">')))
        self.assertFalse(on_page(Need("051-9261170", [], True), page("Call 051-9261171")))

    def test_short_codes_and_amounts_must_stand_alone(self):
        self.assertTrue(on_page(Need("15", [], True), page("Emergency 15")))
        self.assertFalse(on_page(Need("15", [], True), page("Call 1915 or 1500")))
        self.assertTrue(on_page(Need("1150", []), page("Rs. 1,150/-")))
        self.assertFalse(on_page(Need("1150", []), page("Rs. 11,500/-")))

    def test_scripts_are_not_text(self):
        self.assertEqual(watch.text_lines("<p>Fee  Rs 750</p><script>x = 1150</script>"), ["Fee Rs 750"])

    def test_one_of_two_pages_is_enough(self):
        need = Need("1777", ["a", "b"], True)
        self.assertEqual(look(need, {"a": page("no"), "b": page("1777")}), "found")
        self.assertEqual(look(need, {"a": page("no"), "b": page("no")}), "missing")
        self.assertEqual(look(need, {"a": page("no"), "b": Page("refuses programs")}), "unknown")

    def test_every_detail_is_covered(self):
        wanted = watch.needs(CONTACTS, HOSPITALS, OFFICES, GUIDES, FACTS)
        for o in OFFICES:
            for phone in o["phones"]:
                self.assertIn(f"office:{o['id']}:phone:{phone}", wanted)
        for c in CONTACTS:
            for region in c.get("sources", ["phone"]):
                self.assertIn(f"helpline:{c['id']}:{region}:{c['phone']}", wanted)
        for g in GUIDES:
            for n in range(1, len(g["steps"]) + 1):
                self.assertIn(f"guide:{g['id']}:step-{n}:page", wanted)
        self.assertTrue(all(need.urls for need in wanted.values()))


class CompareTests(unittest.TestCase):
    def test_missing_is_outdated_only_if_it_was_seen_before(self):
        pages = {URL: page("nothing here")}
        first = compare(NEED, pages, state(), {}, "2027-01-08")
        self.assertEqual((first.flags, first.by_hand), ({}, list(NEED)))
        later = compare(NEED, pages, state(NEED), {}, "2027-01-08")
        self.assertEqual((later.flags, later.new), ({"office:x:phone:1777": "2027-01-08"}, list(NEED)))

    def test_a_page_that_cannot_be_read_changes_nothing(self):
        broken = {URL: Page("could not be opened")}
        self.assertEqual(compare(NEED, broken, state(NEED), {}, "2027-01-08").flags, {})
        old = {"office:x:phone:1777": "2027-01-01"}
        self.assertEqual(compare(NEED, broken, state(NEED), old, "2027-01-08").flags, old)

    def test_the_mark_goes_when_the_number_is_back_or_corrected(self):
        old = {"office:x:phone:1777": "2027-01-01"}
        back = compare(NEED, {URL: page("1777")}, state(NEED), old, "2027-01-08")
        self.assertEqual((back.flags, back.back), ({}, list(NEED)))
        corrected = {"office:x:phone:1888": Need("1888", [URL], phone=True)}
        self.assertEqual(compare(corrected, {URL: page("1888")}, state(NEED), old, "2027-01-08").flags, {})

    def test_a_deleted_page_is_outdated(self):
        need = {"guide:x:step-1:page": Need("page", [URL])}
        self.assertEqual(list(compare(need, {URL: Page(gone=True)}, state(need), {}, "2027-01-08").flags), list(need))

    def test_a_page_closed_for_repairs_is_not_a_correction(self):
        pages = {URL: page("We will be back soon")}
        watch.drop_empty(pages, state(pages={URL: {"size": 5000}}))
        self.assertEqual(compare(NEED, pages, state(NEED), {}, "2027-01-08").flags, {})

    def test_changed_fees_are_shown(self):
        before = state(pages={URL: {"rules": ["Normal fee Rs 750"]}})
        gone, new, _ = watch.changed_rules(URL, Page(lines=["Normal fee Rs 900", "Visitors 1234"]), before)
        self.assertEqual((gone, new), (["Normal fee Rs 750"], ["Normal fee Rs 900"]))

    def test_old_and_ending_entries_are_listed(self):
        entry = [{"id": "a", "checked": "2026-10-01"}, {"id": "b", "checked": "2026-12-27"}]
        found = watch.old_entries(entry, [{"id": "c", "until": "2027-01-10"}], date(2027, 1, 1))
        self.assertEqual([f.split(":")[0] for f in found], ["a", "c"])

    def test_it_is_due_after_a_week(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(watch, "STATE", Path(folder) / "watch.json"):
            self.assertTrue(watch.is_due())
            watch.STATE.write_text('{"day": "2027-01-01"}', encoding="utf-8")
            self.assertFalse(watch.is_due(date(2027, 1, 7)))
            self.assertTrue(watch.is_due(date(2027, 1, 8)))


class MarkTests(unittest.TestCase):
    """What a visitor sees after the check found something."""

    def site(self, flags):
        with tempfile.TemporaryDirectory() as folder:
            builder.build(CONTACTS, HOSPITALS, OFFICES, GUIDES, site=Path(folder) / "site", flags=flags)
            return {p.name: p.read_text(encoding="utf-8") for p in (Path(folder) / "site").glob("*.html")}

    def test_marks_are_on_the_right_pages(self):
        clean = self.site({})
        self.assertFalse([n for n, text in clean.items()
                          if "no longer on the official page" in text or "changed after we checked" in text])
        flags = dict.fromkeys(("office:nadra:phone:1777", "guide:lost-cnic:step-1:page",
                               "helpline:police:punjab:15"), "2027-01-08")
        marked = self.site(flags)
        self.assertIn("1777 is no longer on the official page", marked["offices.html"])
        self.assertIn("1777 is no longer on the official page", marked["ask.html"])
        self.assertIn("changed after we checked", marked["guide-lost-cnic.html"])
        self.assertNotIn("changed after we checked", marked["guide-passport.html"])
        # Nobody in danger should hesitate because a website was redesigned.
        self.assertNotIn("15 is no longer", marked["index.html"])

    def test_hospitals_become_unconfirmed(self):
        flags = {"hospital:pims:phone:051-9261170": "2027-01-08"}
        pims = next(h for h in recheck(HOSPITALS, flags) if h["id"] == "pims")
        self.assertEqual(pims["phone_status"], "unconfirmed")
        ready = next(h for h in HOSPITALS if h["emergency_status"] == "official")
        flags = {f"hospital:{ready['id']}:emergency:page": "2027-01-08"}
        self.assertNotIn(ready["id"], [h["id"] for h in public_view(recheck(HOSPITALS, flags))])

    def test_the_public_version_is_refused(self):
        problems = builder.problems_for_public(CONTACTS, [], [], [], {"helpline:police:phone:15": "2027-01-08"})
        self.assertIn("helpline:police:phone:15 is no longer on its official page", problems)

    def test_ask_does_not_use_outdated_details(self):
        flags = dict.fromkeys(("fact:cnic-first:text:1150", "guide:lost-cnic:step-1:page"), "2027-01-08")
        before = {p.id: p.text for p in passages(flags={})}
        after = {p.id: p.text for p in passages(flags=flags)}
        self.assertIn("fact:cnic-first", before)
        self.assertNotIn("fact:cnic-first", after)
        self.assertNotEqual(before["guide:lost-cnic"], after["guide:lost-cnic"])
        self.assertNotIn(GUIDES[0]["steps"][0]["en"][:30], after["guide:lost-cnic"])

    def test_ask_skips_a_guide_with_no_steps_left(self):
        steps = len(GUIDES[0]["steps"])
        flags = {f"guide:{GUIDES[0]['id']}:step-{n}:page": "2027-01-08" for n in range(1, steps + 1)}
        self.assertNotIn(f"guide:{GUIDES[0]['id']}", {p.id for p in passages(flags=flags)})


class ReadingTests(unittest.TestCase):
    """Uses a small website on this computer."""

    @classmethod
    def setUpClass(cls):
        class Site(BaseHTTPRequestHandler):
            visits = []

            def do_GET(self):
                self.visits.append(self.path)
                if self.path == "/moved":
                    self.send_response(302)
                    self.send_header("Location", "/pagenotfound")
                    self.end_headers()
                    return
                answers = {"/robots.txt": (200, "text/plain", b"User-agent: *\nDisallow: /private"),
                           "/ok": (200, "text/html; charset=utf-8", "<p>فیس Rs 750</p>".encode()),
                           "/pagenotfound": (200, "text/html", b"Sorry"), "/file": (200, "application/pdf", b"%PDF"), "/closed": (403, "text/html", b"no")}
                code, kind, body = answers.get(self.path, (404, "text/html", b"none"))
                self.send_response(code)
                self.send_header("Content-Type", kind)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        cls.site = Site
        cls.server = HTTPServer(("127.0.0.1", 0), Site)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.root = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def test_pages_are_read_politely(self):
        urls = [self.root + p for p in ("/ok", "/gone", "/file", "/private", "/closed", "/after")]
        with mock.patch.object(watch, "PAUSE", 0):
            pages = watch.read_all(urls)
        ok, gone, file, private, closed, after = (pages[u] for u in urls)
        self.assertEqual((ok.lines, ok.problem), (["فیس Rs 750"], ""))
        self.assertTrue(gone.gone)
        self.assertIn("pdf", file.problem)
        self.assertIn("not to read", private.problem)
        self.assertEqual((closed.problem, after.problem), (watch.REFUSED, watch.REFUSED))
        # It stays away from pages the rules exclude, and stops when it is refused.
        self.assertNotIn("/private", self.site.visits)
        self.assertNotIn("/after", self.site.visits)

    def test_a_hidden_not_found_page_is_gone(self):
        self.assertTrue(watch.read_page(self.root + "/moved").gone)

    def test_a_site_that_is_down_is_not_gone(self):
        read = watch.read_page("http://127.0.0.1:9/x")
        self.assertFalse(read.gone)
        self.assertIn("could not be opened", read.problem)


if __name__ == "__main__":
    unittest.main()
