"""Tests for the data checks, the call list and the built page."""

import copy
import re
import tempfile
import unittest
from datetime import date, timedelta
from html.parser import HTMLParser
from pathlib import Path

import build as builder
from checklist import record
from records import check, dial, load, public_view

CONTACTS, HOSPITALS = load()
TODAY = date.today().isoformat()


def hospital(id):
    return copy.deepcopy(next(h for h in HOSPITALS if h["id"] == id))


class Page(HTMLParser):
    """Collects links, language blocks and unclosed tags."""

    VOID = {"meta", "link", "br", "img", "input"}

    def __init__(self, text):
        super().__init__()
        self.links, self.open, self.errors = [], [], []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        if tag not in self.VOID:
            self.open.append(tag)
        if tag == "a":
            self.links.append(dict(attrs)["href"])

    def handle_endtag(self, tag):
        if not self.open or self.open.pop() != tag:
            self.errors.append(tag)


class DataTests(unittest.TestCase):
    def test_dialling(self):
        for phone, right in (("15", "15"), ("1122", "1122"), ("051-9261170", "+92519261170"),
                             ("051-111-644-911", "+9251111644911"), ("0335-1527300", "+923351527300")):
            self.assertEqual(dial(phone), right)
        for bad in ("", "5", "051", "9261170", "abc", "051-92611701234"):
            with self.subTest(bad), self.assertRaises(ValueError):
                dial(bad)

    def test_bad_entries_are_caught(self):
        for change in ({"phone": "12345678"}, {"lat": 73.05, "lon": 33.70}, {"map_source": "http://x"},
                       {"kind": "dental"}, {"name_ur": ""}, {"checked": "2999-01-01"},
                       {"phone_status": "yes"}, {"emergency_status": "called"},
                       {"emergency_status": "official", "emergency_source": None}):
            with self.subTest(change):
                self.assertTrue(check(hospital("pims") | change, hospital=True))
        self.assertTrue(check(CONTACTS[0] | {"status": "unconfirmed"}, hospital=False))

    def test_main_numbers(self):
        self.assertEqual([c["phone"] for c in CONTACTS if c["main"]], ["15", "1122", "115"])

    def test_no_two_hospitals_share_a_number_or_place(self):
        for key in (lambda h: h["phone"], lambda h: (h["lat"], h["lon"])):
            values = [key(h) for h in HOSPITALS if key(h)]
            self.assertEqual(len(values), len(set(values)))


class CallTests(unittest.TestCase):
    def test_confirming_a_saved_number(self):
        h = hospital("polyclinic")
        record(h, TODAY, emergency="yes")
        self.assertEqual((h["phone_status"], h["emergency_status"], h["called_on"]), ("called", "called", TODAY))
        self.assertEqual(check(h, hospital=True), [])
        self.assertEqual(public_view([h]), [h])

    def test_new_number(self):
        h = hospital("fauji")
        record(h, TODAY, emergency="yes", phone="051-1234567")
        self.assertEqual((h["phone"], h["phone_status"]), ("051-1234567", "called"))
        self.assertEqual(check(h, hospital=True), [])

    def test_no_emergency_department_is_never_public(self):
        h = hospital("shifa")
        record(h, TODAY, emergency="no")
        self.assertEqual(public_view([h]), [])

    def test_wrong_number_is_removed(self):
        h = hospital("dhq")
        record(h, TODAY, wrong=True)
        self.assertIsNone(h["phone"])
        self.assertEqual(check(h, hospital=True), [])

    def test_mistakes_are_refused(self):
        for id, options in (("fauji", {"emergency": "yes"}), ("dhq", {}),
                            ("dhq", {"emergency": "yes", "phone": "12"}),
                            ("dhq", {"emergency": "yes", "wrong": True})):
            before = hospital(id)
            after = hospital(id)
            with self.subTest(id=id, options=options), self.assertRaises(SystemExit):
                record(after, TODAY, **options)
            self.assertEqual(before, after)


class BuildTests(unittest.TestCase):
    def make(self, hospitals=HOSPITALS, public=False, contacts=CONTACTS):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        site = Path(folder.name) / "site"
        version = builder.build(contacts, hospitals, public, site)
        return site, version, (site / "index.html").read_text(encoding="utf-8")

    def ready(self):
        """Pretend every hospital was called today, except one with no emergency department."""
        hospitals = copy.deepcopy(HOSPITALS)
        for h in hospitals:
            record(h, TODAY, "no" if h["id"] == "dhq" else "yes", h["phone"] or "051-1234567")
        return hospitals

    def test_every_number_is_in_the_plain_page(self):
        _, _, text = self.make()
        links = Page(text).links
        for entry in CONTACTS + [h for h in HOSPITALS if h["phone"]]:
            self.assertIn("tel:" + dial(entry["phone"]), links)

    def test_page_is_well_formed_and_in_both_languages(self):
        _, _, text = self.make()
        page = Page(text)
        self.assertEqual((page.errors, page.open), ([], []))
        self.assertEqual(text.count('class="t" lang="en"'), text.count('class="t" lang="ur"'))

    def test_test_version_warns(self):
        _, _, text = self.make()
        self.assertIn("Test version", text)
        self.assertIn("Number not confirmed", text)

    def test_public_version_is_refused_until_ready(self):
        few = [h for h in HOSPITALS if h["id"] in ("pims", "kulsum")]
        with self.assertRaisesRegex(SystemExit, "Not ready"):
            self.make(few, public=True)
        old = (date.today() - timedelta(days=91)).isoformat()
        with self.assertRaisesRegex(SystemExit, "police was last checked 91 days ago"):
            self.make(self.ready(), True, [CONTACTS[0] | {"checked": old}, *CONTACTS[1:]])

    def test_public_version_hides_unconfirmed(self):
        hospitals = self.ready()
        unsure = next(h for h in hospitals if h["id"] == "polyclinic")
        unsure["phone_status"] = "unconfirmed"
        _, _, text = self.make(hospitals, public=True)
        self.assertNotIn("Test version", text)
        self.assertNotIn(dial(unsure["phone"]), text)
        self.assertNotIn('data-id="dhq"', text)
        self.assertNotIn("not confirmed", text.lower())

    def test_text_in_the_data_cannot_become_code(self):
        _, _, text = self.make([hospital("pims") | {"name_en": "<script>alert(1)</script>"}])
        self.assertNotIn("<script>alert", text)

    def test_offline_copy_lists_every_file_and_changes_version(self):
        site, version, _ = self.make()
        worker = (site / "sw.js").read_text(encoding="utf-8")
        for file in site.rglob("*"):
            if file.is_file() and file.name != "sw.js":
                self.assertIn(f'"{file.relative_to(site).as_posix()}"', worker)
        self.assertNotIn("{{", worker)
        self.assertFalse(list(site.rglob("*.template.*")))
        changed = [CONTACTS[0] | {"for_en": "Something new"}, *CONTACTS[1:]]
        self.assertNotEqual(self.make(contacts=changed)[1], version)

    def test_page_loads_nothing_from_other_sites(self):
        _, _, text = self.make()
        for address in re.findall(r'(?:src|<link[^>]*href)="([^"]+)"', text):
            self.assertFalse(address.startswith(("http", "//")), address)


if __name__ == "__main__":
    unittest.main()
