# Citizen helper: emergency page

Emergency numbers and nearby hospitals for Islamabad and Rawalpindi, in English and Urdu.
It opens without internet after the first visit.

> **A student project, not a government website.** This is a test version: some hospital
> details still need a phone call to confirm them. In danger, call 15 or 1122.

## What it does

- Large call buttons for police (15), rescue (1122) and Edhi ambulance (115)
- 14 hospitals, sorted by distance from you, with directions
- Other helplines, such as cybercrime, women's safety and motorway police
- The source and check date on every hospital and on each of the other helplines

No AI is used here. In an emergency, a number must be right and instant.

## How it stays trustworthy

- **Every entry has a source and a date** in `data/`. The build stops if one is missing or wrong.
- **Unconfirmed details are marked**, and `build.py --public` leaves them out completely.
- **The public version is refused** until at least 10 hospitals have a confirmed emergency
  department and nothing was checked more than 90 days ago.
- **Old data warns the reader**, even on a phone that has been offline for months.
- **Your location stays on your phone.** It is used to sort the list and is not saved. The map
  loads only if you open it, and OpenStreetMap can then see which area you are viewing.

## Run it

You need Python 3.13 or newer and nothing else.

```powershell
python build.py
python -m http.server 8780 --bind 127.0.0.1 -d site
```

Open http://127.0.0.1:8780.

## Record a phone call

```powershell
python checklist.py
python checklist.py polyclinic --emergency yes
python checklist.py fauji --phone 051-1234567 --emergency yes
python checklist.py dhq --wrong
```

The first line lists who still needs a call. **Never call 15, 1122 or 115 to test them.**

## Tests

```powershell
python -m unittest
```

## Files

| File | Purpose |
|---|---|
| `data/contacts.json`, `data/hospitals.json` | The numbers, places, sources and dates |
| `records.py` | Loads and checks the data |
| `checklist.py` | Lists and records phone checks |
| `build.py` | Makes the website in `site/` |
| `web/` | Page, styles, script, offline support |

## Known limits

- Distances are in a straight line, not by road.
- Islamabad's own 1122 service is still being upgraded, so the page also gives 15 and 115.
- The national 911 number is left out because no current official source confirming it was found.
- A native Urdu reader should review the Urdu text.

## Credits

Hospital locations: [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors, under
the ODbL. Map: [Leaflet](https://leafletjs.com), under the BSD 2-Clause licence.
