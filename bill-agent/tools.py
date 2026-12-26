"""The only things the AI can do.

Each tool has a description the model reads and a Python function we run.
There is deliberately no tool to approve, delete or mark a bill as paid.
"""

from store import CATEGORIES, BillError

_DATE = "Date as YYYY-MM-DD."
_FILTERS = {
    "text": {"type": "string", "description": "Part of a company name or note."},
    "category": {"type": "string", "enum": list(CATEGORIES)},
    "date_from": {"type": "string", "description": f"Earliest bill date. {_DATE}"},
    "date_to": {"type": "string", "description": f"Latest bill date. {_DATE}"},
    "paid": {"type": "boolean", "description": "true: paid only. false: unpaid only."},
}

DECLARATIONS = [
    {
        "name": "search_bills",
        "description": "List saved bills, newest first. Returns at most 50, plus how many matched. "
                       "Use total_spent for sums; never add up this list yourself.",
        "parameters_json_schema": {"type": "object", "properties": _FILTERS},
    },
    {
        "name": "total_spent",
        "description": "Add up saved bills by bill date, with a separate total for each currency. "
                       "Use group_by to compare months, categories or companies.",
        "parameters_json_schema": {"type": "object", "properties": _FILTERS | {
            "group_by": {"type": "string", "enum": ["month", "category", "company"]}}},
    },
    {
        "name": "bills_due",
        "description": "Unpaid bills that are overdue or due in the next few days.",
        "parameters_json_schema": {"type": "object", "properties": {
            "days": {"type": "integer", "description": "How many days ahead, 0 to 366. Default 7."}}},
    },
    {
        "name": "propose_bill",
        "description": "Propose a new bill the user described in chat. It is NOT saved until the "
                       "user approves it on the page. Only use details the user gave.",
        "parameters_json_schema": {"type": "object", "properties": {
            "company": {"type": "string"},
            "category": {"type": "string", "enum": list(CATEGORIES)},
            "amount": {"type": "string", "description": "Digits only, such as 4560.50."},
            "currency": {"type": "string", "description": "3-letter code. Default PKR."},
            "bill_date": {"type": "string", "description": _DATE},
            "due_date": {"type": "string", "description": _DATE},
            "note": {"type": "string"},
        }, "required": ["company", "category", "amount"]},
    },
]

_ALLOWED = {d["name"]: set(d["parameters_json_schema"]["properties"]) for d in DECLARATIONS}


def run_tool(store, name, args):
    """Run one tool. Mistakes come back as {"error": ...} so the AI can fix them."""
    args = {k: v for k, v in (args or {}).items() if v is not None and v != ""}
    if name not in _ALLOWED:
        return {"error": f"There is no tool called {name}"}
    unknown = set(args) - _ALLOWED[name]
    if unknown:
        return {"error": f"{name} does not accept: {', '.join(sorted(unknown))}"}
    try:
        if name == "search_bills":
            return store.search(**args)
        if name == "total_spent":
            return {"totals": store.totals(**args)}
        if name == "bills_due":
            days = args.get("days", 7)
            if isinstance(days, float) and days.is_integer():
                days = int(days)  # JSON numbers can arrive as 7.0
            bills = store.due(days)
            # Two lists, because a model reading one mixed list confused them.
            return {"due_soon": [b for b in bills if b["state"] == "due"],
                    "already_overdue": [b for b in bills if b["state"] == "overdue"]}
        args.setdefault("bill_date", store.today().isoformat())
        return {"proposal_id": store.add_draft(args),
                "status": "waiting for the user's approval on the page"}
    except BillError as error:
        return {"error": str(error)}
