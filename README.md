# Agentic-AI

A ladder of AI projects, built one at a time, from first principles up to a
deployable service. See [ROADMAP.md](ROADMAP.md) for the full plan.

| # | Project | Status |
|---|---------|--------|
| 1 | [Semantic search from scratch](01-semantic-search/) | done |
| 2 | [Neural embeddings, chunking, hybrid retrieval](02-embeddings-hybrid/) | done |
| 3 | RAG question answering | next |
| 4 | [Tool-using agent: bills and expenses](bill-agent/) | done |
| 5 | Tabular ML pipeline | |
| 6 | Vision classifier + deployment | |
| 7 | Production RAG service | |

## Real-life projects

| Project | What it does | Built with |
|---------|--------------|------------|
| [Bill and expense agent](bill-agent/) | Reads bill photos, then answers questions about spending and due dates | Python, Gemini, SQLite |
| [Citizen helper](citizen-helper/) (test version) | Emergency numbers, hospitals, step-by-step guides and government contacts for Islamabad and Rawalpindi, with AI answers from checked sources | Python, Gemini, FastAPI, JavaScript |
| [Medicine reminder bot](medicine-reminder-bot/) | Reminds a parent on WhatsApp and alerts the family if a dose isn't confirmed | Python, WhatsApp Cloud API, SQLite |

## Running a project

Each folder is self-contained with its own README.

```bash
cd 01-semantic-search
python evaluate.py
```

Project 1 needs only numpy. Project 2 onward use the repo's `.venv`:

```bash
.venv\Scripts\activate
```
