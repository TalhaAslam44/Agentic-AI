"""Run the whole site, with the Ask page, on this computer only.

  python server.py     then open http://127.0.0.1:8780

Ask is not for the public yet: on Gemini's free tier, Google may use the questions.
"""

from typing import Literal

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import build
from ask import AIError, Ask
from records import REGIONS, load, load_help
from watch import is_due

PORT = 8780


class Question(BaseModel):
    question: str = Field(min_length=2, max_length=500)
    skip_urgent: bool = False
    area: Literal["", *REGIONS] = ""


def make_app(ask, site=build.SITE, port=PORT):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    @app.middleware("http")
    async def this_computer_only(request: Request, call_next):
        # Stops other websites from using this page through the browser.
        origin = request.headers.get("origin")
        allowed = request.headers.get("host") in hosts and (
            origin is None or origin in {f"http://{h}" for h in hosts})
        if request.method == "POST" and request.headers.get("x-citizen-helper") != "1":
            allowed = False
        if not allowed:
            return JSONResponse({"error": "Not allowed"}, 403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-cache"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    # The pages ask this to find out if the program is running. It is never in the saved copy.
    @app.get("/api/status")
    def status():
        return {"program": "citizen-helper"}

    # A plain function, not async: FastAPI runs it in a thread, so a slow answer
    # doesn't hold up the emergency page.
    @app.post("/api/ask")
    def ask_question(body: Question):
        try:
            return ask.answer(body.question.strip(), body.skip_urgent, body.area)
        except AIError as error:
            return JSONResponse({"error": str(error)}, 502)

    app.mount("/", StaticFiles(directory=site, html=True))
    return app


if __name__ == "__main__":
    contacts, hospitals = load()
    build.build(contacts, hospitals, *load_help())
    if is_due():
        print("The weekly check is due. In another window, run: python watch.py")
    print(f"Citizen helper: http://127.0.0.1:{PORT}   (Ctrl+C to stop)")
    uvicorn.run(make_app(Ask()), host="127.0.0.1", port=PORT, log_level="warning", access_log=False)
