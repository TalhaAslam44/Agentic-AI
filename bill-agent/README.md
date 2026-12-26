# Bill and expense agent

Upload a photo of a bill. An AI reads it, you check the details, and then you can ask
questions such as "Which bills are due this week?" or "How much did I spend on
electricity this year?"

A learning project: the agent loop is written by hand, with no agent framework, and it
uses only free resources.

## How it works

```
photo -> Gemini reads it -> draft -> you check and approve -> SQLite
question -> Gemini picks a tool -> Python runs it -> Gemini answers
```

- **You approve everything.** The AI can only create drafts. It has no tool to approve,
  delete or mark a bill as paid.
- **Python does the sums.** The AI asks for a total, and the database adds it up. Money is
  stored in whole paisa, so totals are exact, and currencies are never mixed.
- **You can see its work.** Each answer lists the tools it called and what came back.
- **It cannot loop forever.** A question gets at most 6 model calls.
- **Text on a bill is treated as data.** The model that reads photos has no tools.

| Tool | What it does |
|---|---|
| `search_bills` | Finds bills by name, category, date or paid status |
| `total_spent` | Adds bills up, optionally by month, category or company |
| `bills_due` | Lists unpaid bills that are overdue or due soon |
| `propose_bill` | Drafts a bill you described in chat |

## Run it

```powershell
pip install -r requirements.txt
copy .env.example .env
```

Get a free key at [Google AI Studio](https://aistudio.google.com/apikey), paste it after
`GEMINI_API_KEY=` in `.env`, and save. Then:

```powershell
python app.py
```

Open http://127.0.0.1:8770. The `samples` folder has ten made-up bills to try.

## Cost and privacy

- Keep billing **off** on the Google project that owns the key. Past the free limit,
  requests should then fail instead of being charged.
- On the free tier, Google
  [uses what you send to improve its products](https://ai.google.dev/gemini-api/docs/pricing)
  and [people may review it](https://ai.google.dev/gemini-api/terms_preview). Cover names,
  addresses and account numbers before you upload a real bill. Your questions, and the bill
  details used to answer them, are sent too.
- Photos are resized and stripped of hidden data such as GPS location before they are sent.
- Your bills stay in `data/`, which Git ignores. The page is only reachable from your own
  PC and has no password, so do not put it online.

## Tests

```powershell
python -m unittest
python evaluate.py
```

The first uses a simulated Gemini, so it needs no key or internet. The second sends the ten
sample bills to the real Gemini and scores each field.

**Result, 26 December 2026:** `gemini-3.5-flash-lite` got every field right on all ten
samples. These are clean, computer-drawn bills in English, so expect mistakes on real
photos that are blurry, creased, handwritten or in Urdu. That is why you approve each one.

## Files

| File | Purpose |
|---|---|
| `agent.py` | The agent loop |
| `tools.py` | The tools the AI can call |
| `store.py` | Bills, totals and due dates |
| `reader.py` | Photo to bill details |
| `gemini.py` | Calls Gemini and explains errors |
| `app.py`, `index.html` | The local page |
| `evaluate.py`, `samples/` | Accuracy test |

## Limits

- JPG, PNG and WebP photos only, not PDF.
- The free tier allows only so many requests a minute and a day. One question uses about two.
- A saved bill cannot be edited. Delete it and add it again.
- The chart shows your most-used currency.
