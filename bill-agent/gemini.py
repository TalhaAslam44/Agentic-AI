"""One place for calling Gemini and turning its errors into plain words."""

import os
import time

import httpx
from google import genai
from google.genai import errors, types

from config import MODEL


class AIError(Exception):
    """The AI could not answer. The message is safe to show to the user."""


def make_client():
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        raise AIError("No Gemini key found. Add GEMINI_API_KEY to the .env file, then restart.")
    return genai.Client(api_key=key, http_options=types.HttpOptions(timeout=30_000))


def ask(client, contents, config, sleep=time.sleep):
    """Call the model, trying up to 3 times if Google is briefly unavailable."""
    for attempt in range(3):
        try:
            response = client.models.generate_content(
                model=MODEL, contents=contents, config=config)
            break
        except errors.APIError as error:
            if error.code in (500, 503, 504) and attempt < 2:
                sleep(2 ** (attempt + 1))
                continue
            raise AIError(_explain(error)) from error
        except httpx.TimeoutException as error:
            if attempt < 2:
                continue
            raise AIError("Gemini is too slow right now. Please try again later.") from error
        except httpx.HTTPError as error:
            raise AIError("Could not reach Gemini. Check your internet and try again.") from error
    if not response.candidates:
        raise AIError("Gemini blocked this request and gave no answer.")
    reason = response.candidates[0].finish_reason
    if reason and reason != types.FinishReason.STOP:
        raise AIError(f"Gemini stopped before finishing ({reason.name}). Please try again.")
    return response


def _explain(error):
    if error.code == 429:
        if "PerDay" in str(error.details):
            return "Today's free Gemini limit is used up. Please try again tomorrow."
        return "The free Gemini limit was reached. Wait a minute and try again."
    if error.code in (500, 503, 504):
        return "Gemini is busy right now. Please try again in a few minutes."
    if error.code in (401, 403) or "API key" in str(error.message):
        return "Gemini did not accept the key. Check GEMINI_API_KEY in the .env file."
    if error.code == 404:
        return f"The model {MODEL} is not available. Set another GEMINI_MODEL in .env."
    return f"Gemini returned an error ({error.code}). Please try again."
