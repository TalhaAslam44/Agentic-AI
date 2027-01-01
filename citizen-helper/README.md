# Citizen helper

Emergency numbers, step-by-step guides and government contacts for all of Pakistan,
in English and Urdu. It opens without internet after the first visit.

> **A student project, not a government website.** This is a test version: some details are
> not confirmed yet. In danger, call 15 or 1122.

## What it does

**Emergency**
- Large call buttons for police (15), rescue (1122) and Edhi ambulance (115)
- 58 hospitals, sorted by distance from you, with directions
- Other helplines, such as cybercrime, women's safety and motorway police

**Guides:** 10 problems, each with what to bring, the steps, the cost and who to contact
- Lost CNIC, CNIC renewal, B-Form, passport, driving licence
- Reporting a crime (FIR), and what to do if the police refuse
- Online fraud or blackmail, a wrong electricity bill, a government office that isn't helping

**Offices:** 32 offices with phone numbers, websites and how to complain

**Where are you?** Pick your province, and every page shows only what applies there.

The search box understands English, Urdu and Roman Urdu, such as "shanakhti card gum".
None of these three parts uses AI: every number and step comes from the checked lists in `data/`.

**Ask (on your own computer only):** answers a question in English, Urdu or Roman Urdu, using
only the checked lists, and links to its sources.

## How it stays trustworthy

- **Every entry has a source and a date** in `data/`. The build stops if one is missing or wrong.
- **Every guide step links to its page.** It must be a government or state utility website, or
  the step is marked "Not confirmed".
- **No number is assumed to work everywhere.** 15 and 1122 each need an official source for every
  province, or they are not shown as covering it.
- **Unconfirmed details are marked**, and `build.py --public` leaves them out completely.
- **The public version is refused** until at least 10 hospitals in Islamabad and Rawalpindi, and one
  in every other area, have a confirmed emergency department, and nothing was checked more than 90
  days ago.
- **Old data warns the reader**, even on a phone that has been offline for months.
- **A weekly check marks what is outdated.** If a number or fee is no longer on its official page,
  the site says so, Ask leaves out that fee or step, and `build.py --public` refuses to run.
- **Your location stays on your phone.** It is used to sort the list and is not saved. The map
  loads only if you open it, and OpenStreetMap can then see which area you are viewing.

## What is covered

| Area | Hospitals | With an official number | With a confirmed emergency department |
|---|---|---|---|
| Islamabad | 7 | 5 | 2 |
| Punjab | 14 | 7 | 7 |
| Sindh | 10 | 8 | 7 |
| Khyber Pakhtunkhwa | 10 | 9 | 9 |
| Balochistan | 3 | 0 | 0 |
| Azad Kashmir | 11 | 10 | 1 |
| Gilgit-Baltistan | 3 | 0 | 0 |

Each area also has its police office and complaint route. These are the main hospitals, not all of
them. **Balochistan and Gilgit-Baltistan are the weakest:** no official page with a hospital phone
number was found there, so their hospitals only have directions.

## Run it

You need Python 3.13 or newer.

```powershell
pip install -r requirements.txt
copy .env.example .env
python server.py
```

Open http://127.0.0.1:8780. Only the Ask page needs a key: get a free one at
[Google AI Studio](https://aistudio.google.com/apikey), keep billing **off**, and paste it into
`.env`. If `.env` has no key, the one in `../bill-agent/.env` is used.

Keep that window open while you use the site. Your browser saves a copy, so the pages open even
when the program is off. They then show a message saying so, which goes away when you start it. If
you see "The numbers have been updated", press Refresh to get the newest version.

To build only the website, with no extra packages, run `python build.py`.

## How Ask works

```
question -> urgent? ---------- yes -> call buttons, no AI
               |
               no -> remove CNIC, phone and bank numbers
                  -> find the 12 best passages (search.py, no AI)
                  -> Gemini answers and says which passages it used
                  -> check the answer -> show it with its sources
                                    \-> failed 3 times: show links instead
```

- **Search:** BM25 on words, plus BM25 on 3- and 4-letter pieces, which forgives Roman Urdu
  spelling. The two rankings are combined.
- **Phone numbers never come from the AI.** They are hidden from it, and the contact cards come
  from the checked list.
- **Every number in an answer must be in the passages it used.** If not, the AI gets two more
  tries, and then the page shows links instead of an answer.
- **It works out the area** from a place or electricity company in the question, or from the area you
  picked, and then reads only what applies there. If it can't tell, it gives the general step and
  asks you to choose your area, instead of listing all seven.
- **It says when it doesn't know,** and refuses medical questions, news and private details.
- **Ask is left out of the public version.** On the free tier, Google can use the questions.

### Test results

100 questions in three languages, written before the search code: 77 to answer, 13 it should
refuse, and 10 emergencies. Another 21 questions were never used to improve it. When the other
provinces were added, 22 more were written about them, such as "Quetta police refused my case".

| Run | 100 questions | 21 unseen | 22 about areas |
|---|---|---|---|
| 27 December 2026, first version | 94 | | |
| After reading every answer and fixing causes | 98, 99, 98 | 21, 20 | |
| 31 December, Islamabad and Rawalpindi | 100 | 21 | |
| 1 January 2027, all provinces added | 98 | 21 | 21 |
| **After fixing what reading the answers showed** | **100** | **21** | **20** |
| After three more small fixes | not run again | not run again | 21 |

All emergencies and refusals passed in every full run. Before the last small fix, the 17 other
questions they touch were asked again, and all passed. In the last area run, the one marked wrong named the right
office in a different word. Three older questions now also accept "your electricity company",
because IESCO is no longer the only right answer.

The model is not perfectly steady, so expect a point or two of change between runs. A pass means the
right source, the right facts and the right language, and no office from the wrong province. It
doesn't measure how natural the Urdu sounds.

**100 marks doesn't mean 100 perfect answers.** Reading all of them on 31 December found two that
passed but got a fact wrong. One said to collect your papers from the traffic office after
the 10 days, when by then they are with the magistrate. The other said a disabled person can get a
CNIC only if they can't give fingerprints. Other runs got both right. A few more answers had
clumsy or garbled sentences. So the page tells people to read the linked source before they pay or
travel.

## The weekly check

```powershell
python watch.py
```

It needs internet but no key and no AI, and takes under a minute. `server.py` reminds you when a
week has passed. It reads every official page the data came from and looks for each phone number,
fee and number of days we show.

```
found on its page ----------------> fine
was there before, now missing ----> look again after 10 seconds -> still missing -> marked on the site
page closed, broken or refuses ---> nothing is marked, but the report lists it for you to open
```

- **It never corrects anything.** Read the page, then change `data/`. The mark then goes away by
  itself at the next check.
- **15, 1122 and 115 are never marked on the page,** because a redesigned website must not make
  anyone hesitate to call. The report tells you instead.
- **It also lists** changed lines about money or time, entries that are almost 90 days old, and
  temporary rules that are about to end.
- **It is polite:** one page at a time per website, and it follows each site's rules for programs.

Run of 1 January 2027, with all areas: 313 of 393 details were found on their pages, and none was
missing. The other 80 could not be checked: 78 are on NADRA's and the cybercrime agency's websites,
which refuse programs, 1 is in a PDF and 1 page did not open. Open those yourself.

## Record a phone call

```powershell
python checklist.py
python checklist.py polyclinic --emergency yes
python checklist.py fauji --phone 051-1234567 --emergency yes
python checklist.py dhq --wrong
```

The first line lists what is left to check. **Never call 15, 1122 or 115 to test them.**

If a guide step is marked "Not confirmed", read its page. If the step is right:

```powershell
python checklist.py --guide online-fraud --step 1
```

## Tests

```powershell
python -m unittest
python evaluate_ask.py
```

The first runs 90 tests and needs no key or internet. The second sends the 100 questions to the
real AI, slowly enough for the free limit, so it takes about 7 minutes. Add
`--file tests/areas.json` or `--file tests/unseen.json` for the other questions. The free limit is 500
requests a day, shared with any other project that uses the same key and model.

## Files

| File | Purpose |
|---|---|
| `data/` | Helplines, hospitals, offices and guides, with sources and dates |
| `records.py` | Loads and checks the data |
| `checklist.py` | Lists what still needs checking, and records it |
| `watch.py` | The weekly check of the official pages |
| `build.py` | Makes the website in `site/` |
| `search.py` | Finds the passages for a question |
| `safety.py` | Urgent messages, private numbers and answer checks |
| `ask.py` | Gets and checks an AI answer |
| `server.py` | Runs the site and the Ask page on this computer |
| `evaluate_ask.py`, `tests/` | The test questions, and the marking |
| `web/` | Page, styles, script, offline support |

## Known limits

- Distances are in a straight line, not by road.
- 1122 doesn't reach every district yet, mainly in Balochistan, Azad Kashmir and Gilgit-Baltistan,
  and Islamabad's service is still being upgraded, so the page also gives 15 and 115.
- Some hospitals have a number but no known position. They are listed at the end, with a note that
  one may be nearer.
- The FIR guides use Punjab and Islamabad Police pages. Other areas may differ in details.
- There is no driving licence guide for Sindh, Balochistan, Azad Kashmir or Gilgit-Baltistan,
  because no official page for it could be read.
- The national 911 number is left out because no current official source confirming it was found.
- Fees and rules change. The guides show the date they were checked.
- The police guides are general information, not legal advice, and no lawyer has reviewed them.
- The cybercrime agency's website blocks automated reading, so the fraud guide relies on a
  government press release and two unconfirmed steps.
- The weekly check finds numbers, not meaning. If a rule changes but its numbers stay the same, or
  a number is still somewhere else on the page, it notices nothing. It ignores one-digit numbers.
- A native Urdu reader should review the Urdu text. The AI's Urdu can also contain odd words.
- Ask treats each question separately. It doesn't remember the last one.

## Credits

Hospital locations: [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors, under
the ODbL. Map: [Leaflet](https://leafletjs.com), under the BSD 2-Clause licence.
