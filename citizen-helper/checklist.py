"""Your phone-check list, and a safe way to record each call.

  python checklist.py                                       show who still needs a call
  python checklist.py polyclinic --emergency yes            the saved number works
  python checklist.py fauji --phone 051-1234567 --emergency yes     save a new number
  python checklist.py dhq --wrong                           the saved number is wrong
  python checklist.py --guide online-fraud --step 1         you read the page and the step is right

Never call 15, 1122 or 115 to test them. Those lines are for real emergencies.
"""

import argparse
from datetime import date

from records import (GUIDES, HOSPITALS, dial_hospital, emergency_ok, guide_ok, load, load_help,
                     phone_ok, save)


def show(hospitals):
    todo = [h for h in hospitals
            if h["emergency_status"] != "no" and not (phone_ok(h) and emergency_ok(h))]
    print(f"{len(hospitals) - len(todo)} of {len(hospitals)} hospitals are done.\n")
    for h in todo:
        ask = []
        if not h["phone"]:
            ask.append("find the emergency number")
        elif not phone_ok(h):
            ask.append("is this number right?")
        if not emergency_ok(h):
            ask.append("is the emergency department open 24 hours, for everyone?")
        print(f"{h['id']:<16} {h['name_en'] + ', ' + h['city_en']:<44} {h['phone'] or 'no number yet':<16} {' '.join(ask)}")


def show_steps(guides):
    steps = [(g["id"], n, s) for g in guides for n, s in enumerate(g["steps"], 1) if not s.get("confirmed", True)]
    print(f"\n{sum(map(guide_ok, guides))} of {len(guides)} guides are fully confirmed.")
    for id, n, step in steps:
        print(f"\n{id}, step {n}: {step['en']}\n  Read: {step['source']}")


def confirm_step(guides, id, number, today):
    """Mark a guide step as right, after a person has read its page."""
    guide = next((g for g in guides if g["id"] == id), None)
    if not guide:
        raise SystemExit("Unknown guide. Use one of: " + ", ".join(g["id"] for g in guides))
    if not number or not 1 <= number <= len(guide["steps"]):
        raise SystemExit(f"Add --step with a number from 1 to {len(guide['steps'])}")
    # read_on keeps a record that a person vouched for a page outside the official list.
    guide["steps"][number - 1].update(confirmed=True, read_on=today)


def record(hospital, today, emergency=None, phone=None, wrong=False):
    """Change one hospital after a call."""
    if wrong:
        if phone or emergency:
            raise SystemExit("Use --wrong on its own")
        hospital.update(phone=None, phone_status=None, phone_source=None, called_on=None)
        return
    if phone:
        try:
            dial_hospital(phone)
        except ValueError as error:
            raise SystemExit(str(error)) from None
        hospital.update(phone=phone, phone_status="unconfirmed", phone_source=hospital["map_source"])
    if not hospital["phone"]:
        raise SystemExit("There is no number saved yet. Add it with --phone")
    if emergency is None:
        raise SystemExit("Add --emergency yes or --emergency no")
    hospital.update(called_on=today, checked=today,
                    emergency_status="called" if emergency == "yes" else "no")
    if hospital["phone_status"] == "unconfirmed":
        hospital["phone_status"] = "called"


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("id", nargs="?")
    parser.add_argument("--emergency", choices=("yes", "no"),
                        help="does it have a 24-hour emergency department for everyone?")
    parser.add_argument("--phone", help="a new number they gave you")
    parser.add_argument("--wrong", action="store_true", help="remove a wrong number")
    parser.add_argument("--guide", help="confirm a step in this guide")
    parser.add_argument("--step", type=int)
    options = parser.parse_args()
    _, hospitals = load()
    _, guides = load_help()
    if options.guide:
        confirm_step(guides, options.guide, options.step, date.today().isoformat())
        save(GUIDES, guides)
        print("Saved. Now run: python build.py\n")
    if options.id:
        match = [h for h in hospitals if h["id"] == options.id]
        if not match:
            raise SystemExit("Unknown id. Use one of: " + ", ".join(h["id"] for h in hospitals))
        record(match[0], date.today().isoformat(), options.emergency, options.phone, options.wrong)
        save(HOSPITALS, hospitals)
        print(f"Saved {match[0]['name_en']}. Now run: python build.py\n")
    show(hospitals)
    show_steps(guides)


if __name__ == "__main__":
    main()
