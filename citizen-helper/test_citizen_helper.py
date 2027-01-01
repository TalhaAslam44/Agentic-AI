"""Tests for the data checks, the call list and the built page."""

import copy
import re
import tempfile
import unittest
from datetime import date, timedelta
from html.parser import HTMLParser
from pathlib import Path

import build as builder
from checklist import confirm_step, record
from records import (REGIONS, area_label, check, check_guide, check_office, dial, guide_ok, is_official, load,
                     load_help, public_view, regions)

CONTACTS, HOSPITALS = load()
OFFICES, GUIDES = load_help()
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
                             ("051-111-644-911", "+9251111644911"), ("0335-1527300", "+923351527300"), ("0800-55055", "080055055")):
            self.assertEqual(dial(phone), right)
        for bad in ("", "5", "051", "9261170", "abc", "051-92611701234"):
            with self.subTest(bad), self.assertRaises(ValueError):
                dial(bad)

    def test_bad_entries_are_caught(self):
        for change in ({"phone": "12345678"}, {"lat": 73.05, "lon": 33.70}, {"map_source": "http://x"},
                       {"kind": "dental"}, {"name_ur": ""}, {"checked": "2999-01-01"},
                       {"phone_status": "yes"}, {"emergency_status": "called"},
                       {"emergency_status": "official", "emergency_source": None}, {"regions": ["mars"]},
                       {"regions": ["sindh"]}, {"city_ur": ""}, {"lat": None}):
            with self.subTest(change):
                self.assertTrue(check(hospital("pims") | change, hospital=True))
        self.assertTrue(check(CONTACTS[0] | {"status": "unconfirmed"}, hospital=False))
        self.assertTrue(check(CONTACTS[0] | {"sources": {"mars": "https://x.gov.pk"}}, hospital=False))
        nowhere = {"lat": None, "lon": None, "map_source": None}
        self.assertEqual(check(hospital("pims") | nowhere, hospital=True), [])
        self.assertTrue(check(hospital("dhq") | nowhere, hospital=True))  # its number is not confirmed

    def test_main_numbers(self):
        self.assertEqual([c["phone"] for c in CONTACTS if c["main"]], ["15", "1122", "115"])

    def test_no_two_hospitals_share_a_number_or_place(self):
        for key in (lambda h: h["phone"], lambda h: h["lat"] and (h["lat"], h["lon"])):
            values = [key(h) for h in HOSPITALS if key(h)]
            self.assertEqual(len(values), len(set(values)))


class AreaTests(unittest.TestCase):
    def test_every_region_has_its_own_proof_for_15_and_1122(self):
        for id in ("police", "rescue"):
            contact = next(c for c in CONTACTS if c["id"] == id)
            self.assertEqual(set(contact["sources"]), set(REGIONS), id)
            self.assertGreaterEqual(len(set(contact["sources"].values())), 6, id)

    def test_every_region_has_hospitals_and_a_police_office(self):
        for region in REGIONS:
            self.assertTrue([h for h in HOSPITALS if region in h["regions"]], region)
            self.assertTrue([o for o in OFFICES if region in regions(o) and "15" in o["phones"]], region)

    def test_a_shared_number_applies_only_where_it_has_a_source(self):
        police = {"sources": {"punjab": "https://a.gov.pk", "sindh": "https://b.gos.pk", "gb": "https://c.gog.pk"}}
        self.assertEqual(regions(police), ("punjab", "sindh", "gb"))
        self.assertEqual(area_label(police), ("Punjab, Sindh and Gilgit-Baltistan", "پنجاب، سندھ اور گلگت بلتستان"))
        self.assertEqual(area_label({"sources": dict.fromkeys(REGIONS, "x")})[0], "All Pakistan")

    def test_page_marks_where_things_apply(self):
        with tempfile.TemporaryDirectory() as folder:
            builder.build(CONTACTS, HOSPITALS, OFFICES, GUIDES, site=Path(folder) / "site")
            pages = {p.name: p.read_text(encoding="utf-8") for p in (Path(folder) / "site").glob("*.html")}
        for name, text in pages.items():
            self.assertEqual(text.count("<option"), len(REGIONS) + 1, name)
        self.assertIn('data-helpline="women-ict" data-areas="ict"', pages["index.html"])
        self.assertIn('id="nadra" data-words="shanakhti card id card bform">', pages["offices.html"])
        # The big call buttons are never hidden, whatever the person picks.
        calls = re.findall(r'<a class="call"[^>]*>', pages["index.html"])
        self.assertEqual(len(calls), 3)
        self.assertNotIn("data-areas", "".join(calls))


class GuideTests(unittest.TestCase):
    def guide(self, id="lost-cnic"):
        return copy.deepcopy(next(g for g in GUIDES if g["id"] == id))

    def test_official_websites(self):
        for url in ("https://www.nadra.gov.pk/x", "https://iesco.com.pk", "https://ccms.pitc.com.pk/"):
            self.assertTrue(is_official(url), url)
        for url in ("http://www.nadra.gov.pk", "https://nadra.gov.pk.example.com", "https://fakeiesco.com.pk",
                    "https://example.com/?a=.gov.pk", "https://arynews.tv", None):
            self.assertFalse(is_official(url), url)

    def test_bad_guides_are_caught(self):
        ids = [o["id"] for o in OFFICES]
        self.assertEqual(check_guide(self.guide(), ids), [])
        news = self.guide()
        news["steps"][0]["source"] = "https://arynews.tv/story"
        self.assertTrue(check_guide(news, ids))
        no_urdu = self.guide()
        no_urdu["steps"][1]["ur"] = ""
        self.assertTrue(check_guide(no_urdu, ids))
        local = [dict(s, area=area) for s, area in zip(self.guide()["steps"], ("Punjab", "Sindh"))]
        self.assertTrue(check_guide(self.guide() | {"steps": local}, ids))  # no general sentence for Ask
        local[0]["general"] = "Do this."
        self.assertEqual(check_guide(self.guide() | {"steps": local}, ids), [])
        for change in ({"steps": []}, {"offices": ["nobody"]}, {"cost_source": None}, {"checked": "2999-01-01"}):
            with self.subTest(change):
                self.assertTrue(check_guide(self.guide() | change, ids))

    def test_bad_offices_are_caught(self):
        self.assertTrue(check_office(OFFICES[0] | {"phones": ["12345678"]}))
        self.assertTrue(check_office(OFFICES[0] | {"complain_link": "https://example.com"}))
        self.assertTrue(check_office(OFFICES[0] | {"phone_labels": {"051-1234567": ["Gilgit", "گلگت"]}}))

    def test_confirming_a_step(self):
        guides = copy.deepcopy(GUIDES)
        for bad in (("nothing", 1), ("online-fraud", 0), ("online-fraud", None), ("online-fraud", 99)):
            with self.subTest(bad), self.assertRaises(SystemExit):
                confirm_step(guides, *bad, TODAY)
        fraud = next(g for g in guides if g["id"] == "online-fraud")
        self.assertFalse(guide_ok(fraud))
        for number in (1, 2):
            confirm_step(guides, "online-fraud", number, TODAY)
        self.assertTrue(guide_ok(fraud))
        self.assertEqual(check_guide(fraud, [o["id"] for o in OFFICES]), [])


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
    def make(self, hospitals=HOSPITALS, public=False, contacts=CONTACTS, guides=GUIDES):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        site = Path(folder.name) / "site"
        version = builder.build(contacts, hospitals, OFFICES, guides, public, site)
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
        site, _, _ = self.make()
        files = list(site.glob("*.html"))
        self.assertEqual(len(files), 4 + len(GUIDES))
        for file in files:
            text = file.read_text(encoding="utf-8")
            page = Page(text)
            with self.subTest(file.name):
                self.assertEqual((page.errors, page.open), ([], []))
                self.assertEqual(text.count('class="t" lang="en"'), text.count('class="t" lang="ur"'))
                for link in page.links:
                    if not link.startswith(("http", "tel:")):
                        self.assertTrue((site / link.split("#")[0]).is_file(), link)

    def test_every_other_page_offers_emergency_numbers(self):
        site, _, _ = self.make()
        for file in site.glob("*.html"):
            links = Page(file.read_text(encoding="utf-8")).links
            self.assertTrue({"tel:15", "tel:1122"} <= set(links), file.name)

    def test_every_step_shows_its_source(self):
        site, _, _ = self.make()
        for g in GUIDES:
            links = Page((site / f"guide-{g['id']}.html").read_text(encoding="utf-8")).links
            for step in g["steps"]:
                self.assertIn(step["source"], links)

    def test_unconfirmed_guide_is_marked_and_kept_out_of_public(self):
        site, _, _ = self.make()
        self.assertIn("Not confirmed", (site / "guide-online-fraud.html").read_text(encoding="utf-8"))
        site, _, _ = self.make(self.ready(), public=True)
        self.assertFalse((site / "guide-online-fraud.html").exists())
        self.assertNotIn("online-fraud", (site / "guides.html").read_text(encoding="utf-8"))
        self.assertNotIn("Test version", (site / "guides.html").read_text(encoding="utf-8"))

    def test_ask_is_not_in_the_public_version(self):
        site, _, text = self.make(self.ready(), public=True)
        self.assertFalse(list(site.glob("ask*")))
        self.assertNotIn("ask.html", text)

    def test_test_version_warns(self):
        _, _, text = self.make()
        self.assertIn("Test version", text)
        self.assertIn("Number not confirmed", text)

    def test_only_the_version_for_this_computer_talks_about_the_program(self):
        site, _, _ = self.make()
        for file in site.glob("*.html"):
            # Hidden in the page itself: the script shows it only after the check fails.
            self.assertRegex(file.read_text(encoding="utf-8"), r'<p id="program"[^>]* hidden>', file.name)
        site, _, _ = self.make(self.ready(), public=True)
        for file in site.glob("*.html"):
            self.assertNotIn('id="program"', file.read_text(encoding="utf-8"), file.name)

    def test_public_version_is_refused_until_ready(self):
        few = [h for h in HOSPITALS if h["id"] in ("pims", "kulsum")]
        with self.assertRaisesRegex(SystemExit, "Not ready"):
            self.make(few, public=True)
        # Ten good hospitals in one province say nothing about the others.
        one_province = [h | {"regions": ["ict", "punjab"]} for h in self.ready()]
        with self.assertRaisesRegex(SystemExit, "Balochistan: 0 hospitals"):
            self.make(one_province, public=True)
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
        site, _, _ = self.make()
        for file in site.glob("*.html"):
            for address in re.findall(r'(?:src|<link[^>]*href)="([^"]+)"', file.read_text(encoding="utf-8")):
                self.assertFalse(address.startswith(("http", "//")), address)
                self.assertTrue((site / address).is_file(), address)


if __name__ == "__main__":
    unittest.main()
