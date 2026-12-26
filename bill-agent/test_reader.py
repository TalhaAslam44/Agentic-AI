"""Tests for photo reading, with a simulated Gemini."""

import io
import json
import unittest

import httpx
from google.genai import errors, types
from PIL import Image

from gemini import AIError, ask
from reader import MAX_SIDE, prepare_image, read_bill
from store import BillError


def reply(*parts, reason="STOP"):
    return types.GenerateContentResponse(candidates=[types.Candidate(
        content=types.Content(role="model", parts=list(parts)), finish_reason=reason)])


class FakeGemini:
    """Gives prepared replies in order and remembers what it was sent."""

    def __init__(self, *replies):
        self.replies, self.calls, self.models = list(replies), [], self

    def generate_content(self, model, contents, config):
        self.calls.append({"contents": list(contents), "config": config})
        item = self.replies.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def fields(**changes):
    return types.Part(text=json.dumps({
        "is_bill": True, "company": "Sample Electric", "category": "electricity",
        "amount": "4560.00", "currency": "PKR", "bill_date": "2026-12-05",
        "due_date": "2026-12-28"} | changes))


def photo(size=(300, 200), kind="JPEG", **options):
    out = io.BytesIO()
    Image.new("RGB", size, "white").save(out, kind, **options)
    return out.getvalue()


def api_error(code, message="problem"):
    return errors.APIError(code, {"error": {"code": code, "message": message}})


class ImageTests(unittest.TestCase):
    def test_location_is_removed_and_photo_turned_upright(self):
        exif = Image.Exif()
        exif[0x0112] = 6  # stored sideways
        exif[0x010F] = "SecretPhoneMaker"
        exif.get_ifd(0x8825)[1] = "N"  # GPS block
        original = photo(exif=exif)
        self.assertIn(b"SecretPhoneMaker", original)
        result = prepare_image(original)
        self.assertNotIn(b"SecretPhoneMaker", result)
        image = Image.open(io.BytesIO(result))
        self.assertEqual(image.size, (200, 300))
        self.assertEqual(len(image.getexif()), 0)

    def test_large_photo_is_made_smaller(self):
        image = Image.open(io.BytesIO(prepare_image(photo((4000, 1000)))))
        self.assertEqual(max(image.size), MAX_SIDE)

    def test_other_files_are_refused(self):
        for data in (b"", b"not a photo", b"%PDF-1.7", photo(kind="GIF"), photo()[:200]):
            with self.subTest(data[:8]), self.assertRaises(BillError):
                prepare_image(data)


class ReadTests(unittest.TestCase):
    def test_reads_fields_without_giving_the_model_tools(self):
        fake = FakeGemini(reply(fields()))
        self.assertEqual(read_bill(fake, b"jpeg")["amount"], "4560.00")
        self.assertIsNone(fake.calls[0]["config"].tools)

    def test_nonsense_values_are_left_for_the_person(self):
        fake = FakeGemini(reply(fields(amount="4,56O", due_date="31/02/2026")))
        result = read_bill(fake, b"jpeg")
        self.assertIsNone(result["amount"])
        self.assertIsNone(result["due_date"])
        self.assertEqual(result["bill_date"], "2026-12-05")

    def test_not_a_bill(self):
        with self.assertRaises(BillError):
            read_bill(FakeGemini(reply(fields(is_bill=False))), b"jpeg")

    def test_broken_answers(self):
        for bad in (reply(types.Part(text="{oops")), reply(fields(), reason="MAX_TOKENS"),
                    types.GenerateContentResponse(candidates=[])):
            with self.assertRaises(AIError):
                read_bill(FakeGemini(bad), b"jpeg")


class ErrorTests(unittest.TestCase):
    def test_busy_server_is_retried(self):
        waits = []
        fake = FakeGemini(api_error(503), api_error(504), reply(types.Part(text="ok")))
        self.assertEqual(ask(fake, [], None, sleep=waits.append).text, "ok")
        self.assertEqual(waits, [2, 4])

    def test_slow_answer_is_retried_then_explained(self):
        slow = httpx.ReadTimeout("slow")
        self.assertEqual(ask(FakeGemini(slow, reply(types.Part(text="ok"))), [], None).text, "ok")
        with self.assertRaisesRegex(AIError, "too slow"):
            ask(FakeGemini(slow, slow, slow), [], None)

    def test_errors_are_explained_and_not_retried(self):
        for error, words in ((api_error(429), "Wait a minute"),
                             (api_error(429, "GenerateRequestsPerDay"), "tomorrow"),
                             (api_error(400, "API key not valid"), "did not accept the key"),
                             (api_error(404), "not available"),
                             (httpx.ConnectError("no"), "internet")):
            fake = FakeGemini(error)
            with self.subTest(words), self.assertRaisesRegex(AIError, words):
                ask(fake, [], None)
            self.assertEqual(len(fake.calls), 1)


if __name__ == "__main__":
    unittest.main()
