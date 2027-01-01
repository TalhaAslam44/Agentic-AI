"""Tests for the Ask page, with a simulated AI. No key or internet needed."""

import json
import re
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
from google.genai import errors

from ask import AIError, Ask, Reply
from evaluate_ask import grade
from records import REGIONS, dial, load, load_facts, load_help
from safety import language, problems, remove_private, steps_on_lines, urgent_kind
from search import Search, hide_phones, passages, region_named
from server import make_app

QUESTIONS = json.loads((Path(__file__).parent / "tests" / "questions.json").read_text(encoding="utf-8"))
SEARCH = Search()


class FakeAI:
    """Gives prepared replies in order and remembers what it was sent."""

    def __init__(self, *replies):
        self.replies, self.prompts, self.models = list(replies), [], self

    def generate_content(self, model, contents, config):
        self.prompts.append(contents)
        item = self.replies.pop(0)
        if isinstance(item, Exception):
            raise item
        return SimpleNamespace(text=item.model_dump_json() if isinstance(item, Reply) else item)


def reply(answer="A new one costs Rs 1,500.", used=(1,), covered=True, urgent=False):
    return Reply(covered=covered, urgent=urgent, used=list(used), answer=answer)


def ask_with(*replies):
    fake = FakeAI(*replies)
    return Ask(lambda: fake), fake


class SearchTests(unittest.TestCase):
    def test_right_passage_for_every_test_question(self):
        for q in QUESTIONS:
            if q["sources"]:
                with self.subTest(q["question"]):
                    self.assertTrue({p.id for p in SEARCH.find(q["question"], 12)} & set(q["sources"]))

    def test_with_an_area_only_its_own_rules_are_found(self):
        everything, sindh = passages(), passages(region="sindh")
        self.assertIn("fact:tenant", {p.id for p in everything})
        self.assertNotIn("fact:tenant", {p.id for p in sindh})  # a rule of the Islamabad police
        self.assertIn("guide:lost-cnic", {p.id for p in sindh})
        for p in sindh:
            self.assertFalse({"islamabad-police", "punjab-police", "iesco"} & set(p.offices), p.id)
            self.assertNotIn("Only for Islamabad.", p.text)

    def test_places_in_a_question(self):
        for question, region in (("police in Quetta won't help", "balochistan"), ("لاہور میں لرنر پرمٹ", "punjab"),
                                 ("karachi mein bijli", "sindh"), ("Mirpur Khas passport", "sindh"),
                                 ("Mirpur passport office", "ajk"), ("میرپور خاص میں نادرا", "sindh"),
                                 ("فیصل آباد پولیس", "punjab"), ("from Lahore to Karachi", ""),
                                 ("my CNIC is lost", ""), ("swati ka card", ""), ("gilgit baltistan police", "gb"),
                                 ("IESCO won't answer", "ict"), ("k-electric bill", "sindh"), ("LESCO in Karachi", "sindh"),
                                 ("آئیسکو کا بل", "ict")):
            self.assertEqual(region_named(question), region, question)

    def test_roman_urdu_spellings(self):
        for spelling in ("shanakhti card gum", "shanakti kard gum gaya", "shinakhti card ghum ho gya"):
            self.assertIn("guide:lost-cnic", [p.id for p in SEARCH.find(spelling, 8)], spelling)

    def test_ai_never_sees_a_phone_number(self):
        offices, _ = load_help()
        phones = {p for o in offices for p in o["phones"]} | {c["phone"] for c in load()[0]} | {"8118"}
        for p in passages():
            for phone in phones:
                if len(dial(phone)) > 3:
                    self.assertNotRegex(p.text, rf"(?<![\d,]){re.escape(phone)}(?![\d,])", p.id)
            self.assertNotRegex(p.text, r"[Cc]all \d|@", p.id)

    def test_hiding_phones_keeps_other_numbers(self):
        text, found = hide_phones("Call 15. It takes 15 days and Rs 1,055. Dial 1055, or email a@b.gov.pk.",
                                  {"15": "Police", "1055": "Ombudsman"})
        self.assertEqual(text, "Call the police emergency number at the top of the page. It takes 15 days and "
                               "Rs 1,055. Dial the Ombudsman number shown below, or by the email shown below.")
        self.assertEqual(set(found), {"15", "1055"})

    def test_every_number_mentioned_has_a_card(self):
        fraud = next(p for p in passages() if p.id == "guide:online-fraud")
        self.assertIn("the Online Women Police Station number shown below", fraud.text)
        self.assertIn("women-ict", fraud.helplines)

    def test_unconfirmed_steps_and_expired_facts_are_left_out(self):
        fraud = next(p for p in passages() if p.id == "guide:online-fraud")
        self.assertNotIn("arynews", " ".join(fraud.sources))
        self.assertNotIn("screenshots", fraud.text)
        ids = lambda day: {p.id for p in passages(day)}
        self.assertIn("fact:cnic-no-birth-record", ids(date(2026, 12, 31)))
        self.assertNotIn("fact:cnic-no-birth-record", ids(date(2027, 1, 1)))

    def test_facts_are_checked(self):
        self.assertGreater(len(load_facts([o["id"] for o in load_help()[0]])), 30)


class SafetyTests(unittest.TestCase):
    def test_urgent(self):
        for text, kind in (("Chest pain, he can’t breathe!", "medical"), ("AAG LAG GAYI", "fire"),
                           ("میری والدہ بیہوش ہیں", "medical"), ("daaku ghar mein hain", "danger"),
                           ("I want to end my life", "self_harm")):
            self.assertEqual(urgent_kind(text), kind, text)

    def test_not_urgent(self):
        for text in ("fire brigade number", "fir darj karwani hai", "bukhar ki goli", "I was fired from my job",
                     "passport expired", "urgent passport fee", "میرا فون چوری ہو گیا", "driving licence for a car"):
            self.assertIsNone(urgent_kind(text), text)

    def test_private_numbers(self):
        for text in ("35202-1234567-1", "3520212345671", "0300 1234567", "+92 300 1234567", "۰۳۰۰۱۲۳۴۵۶۷",
                     "4111 1111 1111 1111", "PK36SCBL0000001123456702", "AB1234567", "me@example.com"):
            clean, removed = remove_private(f"my number {text} ok")
            self.assertEqual((clean, removed), ("my number [removed] ok", True), text)
        text = "Rs 22,500 for 10 years in 2026, section 22-A"
        self.assertEqual(remove_private(text), (text, False))

    def test_language(self):
        for text, code in (("How do I renew it?", "en"), ("yeh kaise hota hai", "roman"), ("یہ CNIC کیسے بنتا ہے", "ur"),
                           ("CNIC renewal fee", "en")):
            self.assertEqual(language(text), code)

    def test_answer_check(self):
        used = [SimpleNamespace(text="It costs Rs 1,500 and takes 23 days.")]
        self.assertEqual(problems("1. Pay Rs 1500.\n2. Wait 23 days.", used, "en"), [])
        self.assertEqual(problems("یہ ۱۵۰۰ روپے ہے", used, "ur"), [])
        for bad in ("It costs fifteen hundred rupees.", "It costs Rs 1500 शिकायत", "It costs Rs 1,600.", "Call 0300-1234567", "See www.example.com", "یہ 1500 روپے ہے"):
            self.assertTrue(problems(bad, used, "en"), bad)


    def test_working_days_are_not_mixed_up(self):
        used = [SimpleNamespace(text="Normal takes 14 working days and urgent takes 5 working days, plus delivery. A card takes 15 days.")]
        for good, lang in (("It takes 5 working days, or 14 working days.", "en"), ("The card takes 15 days.", "en"),
                           ("یہ 5 کام کے دن میں ملتا ہے", "ur"), ("card 15 din mein banta hai", "roman")):
            self.assertEqual(problems(good, used, lang), [], good)
        for bad, lang in (("The card takes 15 working days.", "en"), ("It takes 5 days.", "en"),
                          ("یہ 5 دن میں ملتا ہے", "ur"), ("yeh 14 din mein milta hai", "roman")):
            self.assertTrue(problems(bad, used, lang), bad)

    def test_number_words(self):
        used = [SimpleNamespace(text="Up to six months in prison. A card takes 15 days and costs Rs 400.")]
        self.assertEqual(problems("Up to 6 months in prison.", used, "en"), [])
        self.assertEqual(problems("کارڈ 15 دن میں بنتا ہے", used, "ur"), [])
        self.assertTrue(problems("کارڈ پندرہ دن میں بنتا ہے", used, "ur"))
        self.assertTrue(problems("Up to 7 months in prison.", used, "en"))

    def test_misspelt_urdu(self):
        used = [SimpleNamespace(text="3")]
        self.assertEqual(problems("شکایت 3 ماہ میں کریں۔ گھر، پھر، بھی، اچھا، پڑھیں، انھیں، ڈھونڈیں، تمھارا", used, "ur"), [])
        for bad in ("3 مہھنے میں کریں", "یہاں 3 بھیھیں", "وفاقی محبسب کو 3 ماہ میں شکایت کریں"):
            self.assertTrue(problems(bad, used, "ur"), bad)

    def test_english_steps_in_a_roman_urdu_answer(self):
        used = [SimpleNamespace(text="")]
        mixed = "NADRA ko darkhwast dein aur fee ada karein.\n1. Go to a NADRA centre or use the app."
        self.assertTrue(problems(mixed, used, "roman"))
        self.assertEqual(problems(mixed.split("\n")[0], used, "roman"), [])

    def test_steps_on_lines(self):
        for text, right in (
                ("Do it. Step 1: Apply. Step 2: Pay.", "Do it.\n1. Apply.\n2. Pay."),
                ("یہ کریں۔ 1۔ جائیں۔ 2۔ دیں۔", "یہ کریں۔\n1. جائیں۔\n2. دیں۔"),
                ("Bring it. 1. Go if over 3. 2. Pay.", "Bring it.\n1. Go if over 3.\n2. Pay."),
                ("Go to NEPRA. 1. Complain online.", "Go to NEPRA. Complain online."),
                ("The child must be over 3. Then pay.", "The child must be over 3. Then pay.")):
            self.assertEqual(steps_on_lines(text), right)


class AskTests(unittest.TestCase):
    QUESTION = "smart card urgent renewal fee"

    def test_answer_with_sources_and_contacts(self):
        ask, fake = ask_with(reply())
        result = ask.answer(self.QUESTION)
        self.assertEqual((result["kind"], result["answer"]), ("answer", "A new one costs Rs 1,500."))
        self.assertTrue(result["sources"][0]["official"][0].startswith("https://www.nadra.gov.pk"))
        self.assertIn("nadra", result["offices"])

    def test_urgent_never_reaches_the_ai(self):
        ask, fake = ask_with(reply("Aap FIR darj karwa sakte hain."))
        self.assertEqual(ask.answer("ghar mein aag lag gayi")["urgent"], "fire")
        self.assertEqual(fake.prompts, [])
        ask.answer("ghar mein aag lag gayi", skip_urgent=True)
        self.assertEqual(len(fake.prompts), 1)

    def test_private_number_never_reaches_the_ai(self):
        ask, fake = ask_with(reply())
        self.assertTrue(ask.answer("My CNIC 35202-1234567-1 is lost, smart card fee?")["removed"])
        self.assertNotIn("1234567", fake.prompts[0])

    def test_made_up_number_is_tried_again_then_refused(self):
        ask, fake = ask_with(reply("It costs Rs 9,999."), reply())
        self.assertEqual(ask.answer(self.QUESTION)["kind"], "answer")
        self.assertIn("9999", fake.prompts[1])
        ask, _ = ask_with(*[reply("It costs Rs 9,999.")] * 3)
        result = ask.answer(self.QUESTION)
        self.assertEqual(result["kind"], "links")
        self.assertNotIn("answer", result)

    def test_answer_without_a_source_is_refused(self):
        for used in ((), (99,), (0,)):
            ask, _ = ask_with(*[reply(used=used)] * 3)
            self.assertEqual(ask.answer(self.QUESTION)["kind"], "links")

    def test_not_covered(self):
        ask, _ = ask_with(reply("", (), covered=False))
        self.assertEqual(ask.answer("what is the cricket score")["kind"], "none")

    def test_steps_go_on_their_own_lines(self):
        ask, _ = ask_with(reply("Do this. 1. Apply. 2. Pay."))
        self.assertEqual(ask.answer(self.QUESTION)["answer"], "Do this.\n1. Apply.\n2. Pay.")

    def test_ai_errors_are_explained(self):
        limit = errors.APIError(429, {"error": {"code": 429, "message": "x"}})
        ask, _ = ask_with(limit)
        with self.assertRaisesRegex(AIError, "free AI limit"):
            ask.answer(self.QUESTION)
        today = errors.APIError(429, {"error": {"code": 429, "message": "x", "details": "GenerateRequestsPerDay"}})
        ask, _ = ask_with(today)
        with self.assertRaisesRegex(AIError, "tomorrow"):
            ask.answer(self.QUESTION)
        ask, _ = ask_with("{oops", "{oops", "{oops")
        with self.assertRaisesRegex(AIError, "usable answer"):
            ask.answer(self.QUESTION)


class ServerTests(unittest.TestCase):
    def client(self, *replies):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        (Path(folder.name) / "index.html").write_text("home", encoding="utf-8")
        ask, self.fake = ask_with(*replies)
        return TestClient(make_app(ask, folder.name), base_url="http://127.0.0.1:8780")

    def test_ask(self):
        client = self.client(reply())
        headers = {"X-Citizen-Helper": "1"}
        self.assertEqual(client.get("/").text, "home")
        self.assertEqual(client.post("/api/ask", json={"question": "smart card fee"}, headers=headers).json()["kind"], "answer")
        for bad in ("", "x" * 501):
            self.assertEqual(client.post("/api/ask", json={"question": bad}, headers=headers).status_code, 422)

    def test_without_an_area_there_is_one_general_step(self):
        everywhere = next(p.text for p in passages() if p.id == "guide:fir-refused")
        self.assertIn("complaint page of your area", everywhere)
        self.assertNotIn("In Sindh,", everywhere)
        sindh = next(p.text for p in passages(region="sindh") if p.id == "guide:fir-refused")
        self.assertIn("In Sindh,", sindh)
        self.assertNotIn("of your area", sindh)

    def test_the_person_is_asked_for_an_area_only_when_it_matters(self):
        question, answer = "police won't register my FIR", reply("Tell a senior officer.")
        for asked, region, pick, offices in ((question, "", True, []), (question, "sindh", False, ["sindh-police"]),
                                             (question + " in Karachi", "", False, ["sindh-police"])):
            ask, _ = ask_with(answer)
            result = ask.answer(asked, region=region)
            self.assertEqual((result["pick_area"], result["offices"]), (pick, offices), (asked, region))

    def test_complaints_about_a_company_show_who_is_next(self):
        self.assertIn("nepra", next(p.offices for p in passages() if p.id == "office:iesco"))

    def test_urdu_names_are_shown_for_urdu_questions_only(self):
        for question, shown in (("گیس کا بل غلط آیا ہے", True), ("my gas bill is wrong", False)):
            ask, fake = ask_with(reply(covered=False))
            ask.answer(question, region="sindh")
            self.assertEqual("سوئی سدرن گیس" in fake.prompts[0], shown, question)

    def test_the_chosen_area_reaches_the_ai(self):
        client = self.client(reply())
        headers = {"X-Citizen-Helper": "1"}
        body = {"question": "smart card fee", "area": "sindh"}
        self.assertEqual(client.post("/api/ask", json=body, headers=headers).status_code, 200)
        self.assertIn("This is about Sindh.", self.fake.prompts[0])
        self.assertEqual(client.post("/api/ask", json=body | {"area": "mars"}, headers=headers).status_code, 422)

    def test_the_page_can_tell_that_the_program_is_running(self):
        self.assertEqual(self.client().get("/api/status").json(), {"program": "citizen-helper"})
        self.assertEqual(self.client().get("/api/status", headers={"Host": "evil.example"}).status_code, 403)

    def test_other_websites_are_refused(self):
        client = self.client(reply())
        body = {"question": "smart card fee"}
        for headers in ({}, {"X-Citizen-Helper": "1", "Origin": "https://evil.example"},
                        {"X-Citizen-Helper": "1", "Host": "evil.example"}):
            self.assertEqual(client.post("/api/ask", json=body, headers=headers).status_code, 403)
        self.assertEqual(self.fake.prompts, [])


class MarkingTests(unittest.TestCase):
    def test_marking_is_strict(self):
        question = {"kind": "answer", "sources": ["guide:passport"], "must": ["5|five", "passport"]}
        good = {"kind": "answer", "language": "en", "answer": "The passport takes 5 days.", "sources": [{"id": "guide:passport"}]}
        self.assertEqual(grade(question, good), [])
        for change in ({"kind": "none"}, {"answer": "The passport takes 15 days."}, {"sources": [{"id": "guide:fir"}]},
                       {"answer": "پاسپورٹ پانچ دن میں ملتا ہے passport 5"}):
            self.assertTrue(grade(question, good | change), change)

    def test_the_area_questions(self):
        questions = json.loads((Path(__file__).parent / "tests" / "areas.json").read_text(encoding="utf-8"))
        known = {p.id for p in SEARCH.passages}
        self.assertEqual({q.get("area") or region_named(q["question"]) for q in questions}, set(REGIONS))
        for q in questions:
            self.assertTrue(set(q["sources"]) <= known, q["id"])
            region = region_named(q["question"]) or q.get("area", "")
            if q["sources"]:
                found = {p.id for p in Search(region=region).find(q["question"], 12)}
                self.assertTrue(found & set(q["sources"]), q["question"])

    def test_an_office_from_another_province_fails(self):
        question = {"kind": "answer", "sources": ["guide:fir"], "must": [], "not": ["punjab-police"]}
        answer = {"kind": "answer", "language": "en", "answer": "Go to the police.", "sources": [{"id": "guide:fir"}]}
        self.assertEqual(grade(question, answer | {"offices": ["sindh-police"], "helplines": []}), [])
        self.assertTrue(grade(question, answer | {"offices": ["punjab-police"], "helplines": []}))

    def test_the_100_questions(self):
        self.assertEqual(len(QUESTIONS), 100)
        self.assertEqual(len({q["question"] for q in QUESTIONS}), 100)
        known = {p.id for p in SEARCH.passages}
        for q in QUESTIONS:
            self.assertTrue(set(q["sources"]) <= known, q["id"])


if __name__ == "__main__":
    unittest.main()
