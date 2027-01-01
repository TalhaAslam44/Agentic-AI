"""Find the checked passages that fit a question. No AI and no internet here.

Two rankings are combined, because each covers the other's weakness:
  words    BM25 (from project 2). Exact words, with rare words counting more.
  letters  Overlapping 3- and 4-letter pieces. Forgives Roman Urdu spelling, where
           "shanakhti", "shanakti" and "shinakhti" are all the same word.

Try it:  python search.py "shanakti card gum"
"""

import re
import sys
import unicodedata
from dataclasses import dataclass, field
from datetime import date

import numpy as np

from records import (EVERYWHERE, applies, area_label, emergency_ok, flagged, load, load_facts, load_flags, load_help,
                     recheck, regions, sources)

# Words that appear in almost any question, in each language.
STOPWORDS = set("""
a an and are as at be but by can do does for from get has have how i if in is it me my of on or
that the this to was what when where which who why will with you your
hai hain ho hun hoon ka ke ki ko se mein main mera meri mere kya kaise kahan kis kaun kaunsi kab
karun karna karwana chahiye raha rahi rahe gaya gayi par aur ye wo hua hui kar sakta sakte
ہے ہیں ہو ہوں کا کے کی کو سے میں میرا میری میرے کیا کیسے کہاں کس کون کب کروں کرنا چاہیے
رہا رہی رہے گیا گئی گئے پر اور یہ وہ ہوا ہوئی کر سکتا سکتے نے ہوتا ہوتی ہوتے لیے
""".split())

_SAME = str.maketrans({"ي": "ی", "ى": "ی", "ك": "ک", "ہ": "ہ", "ه": "ہ", "ة": "ہ",
                       **{chr(0x06F0 + i): str(i) for i in range(10)},
                       **{chr(0x0660 + i): str(i) for i in range(10)}})


def plain(text):
    """One spelling for letters that look the same, and ordinary digits."""
    text = unicodedata.normalize("NFKC", str(text)).lower().translate(_SAME)
    text = re.sub(r"[\u064b-\u0652\u0670]", "", text)      # Urdu vowel marks
    return re.sub(r"(?<=\d),(?=\d)", "", text)             # 1,500 -> 1500


def stem(word):
    """Crude, as in project 2: enough to join "bills" and "bill"."""
    for ending in ("ing", "ies", "ed", "es", "s"):
        if word.isascii() and len(word) > len(ending) + 2 and word.endswith(ending):
            return word[:-len(ending)]
    return word


def words(text):
    return [stem(w) for w in re.findall(r"[^\W_]+", plain(text)) if w not in STOPWORDS]


def letters(text):
    """Pieces of each word, with its start and end marked."""
    return [w[i:i + n] for word in words(text) for w in [f"<{word}>"]
            for n in (3, 4) for i in range(len(w) - n + 1)]


class BM25:
    """Okapi BM25, the version written from scratch in project 2."""

    def __init__(self, texts, split, k1=1.5, b=0.75):
        self.split = split
        docs = [split(t) for t in texts]
        self.vocab = {t: i for i, t in enumerate(sorted({t for d in docs for t in d}))}
        counts = np.zeros((len(docs), len(self.vocab)))
        for row, tokens in enumerate(docs):
            for token in tokens:
                counts[row, self.vocab[token]] += 1
        found = (counts > 0).sum(axis=0)
        self.idf = np.log((len(docs) - found + 0.5) / (found + 0.5) + 1)
        length = counts.sum(axis=1, keepdims=True)
        self.weights = counts * (k1 + 1) / (counts + k1 * (1 - b + b * length / length.mean()))

    def scores(self, question):
        columns = [self.vocab[t] for t in self.split(question) if t in self.vocab]
        return (self.weights[:, columns] * self.idf[columns]).sum(axis=1)


# These two are always on screen, in the red bar.
AT_TOP = {"15": "the police emergency number at the top of the page",
          "1122": "the rescue number at the top of the page"}


@dataclass
class Passage:
    id: str            # such as "guide:lost-cnic"
    title: str
    text: str          # what the AI reads: English, with no phone numbers in it
    index: str         # what is searched: every language and keyword
    link: str          # page on this site, or the official page
    sources: list
    offices: list = field(default_factory=list)
    helplines: list = field(default_factory=list)


def hide_phones(text, names):
    """Swap contact details for a name, so the AI never has a number to copy or mix up.

    names: {"1777": "NADRA", ...}. Returns the text and the numbers that were in it.
    """
    found = []
    for number in sorted(names, key=len, reverse=True):
        # Short codes such as 15 are also ordinary numbers, so they are hidden only after "call".
        before = r"(?<!\d)(?<!\d[,.-])" if len(re.sub(r"\D", "", number)) > 3 else r"(?<=[Cc]all )"
        phrase = AT_TOP.get(number) or f"the {names[number]} number shown below"
        text, count = re.subn(before + re.escape(number) + r"(?!\d|[,.-]\d)", phrase, text)
        if count:
            found.append(number)
            text = text.replace(f"{phrase}, the {names[number]}", phrase)
    text = re.sub(r"(?:by )?email (?:at |to )?[\w.+-]+@[\w-]+(?:\.\w+)+", "by the email shown below", text)
    return re.sub(r"[\w.+-]+@[\w-]+(?:\.\w+)+", "the email shown below", text), found


def _area(entry):
    return "" if set(regions(entry)) == set(EVERYWHERE) else f"Only for {area_label(entry)[0]}."


# Numbers that several offices share, each in its own region.
SHARED = {"118": "electricity company", "8118": "electricity company SMS", "1199": "gas company",
          "1121": "child protection", "1715": "police complaint", "1915": "traffic police"}


def phone_names(contacts, offices):
    return {c["phone"]: c["name_en"] for c in contacts} | {p: o["name_en"] for o in offices for p in o["phones"]} | SHARED


def passages(today=None, flags=None, region=None):
    """Everything the search can find. With a region, only what applies there."""
    today = (today or date.today()).isoformat()
    flags = load_flags() if flags is None else flags
    contacts, hospitals = load()
    offices, guides = load_help()
    names = phone_names(contacts, offices)
    contacts, offices, guides = ([e for e in entries if applies(e, region)] for entries in (contacts, offices, guides))
    here = {o["id"] for o in offices}
    found = []

    for g in guides:
        # Whatever nobody has confirmed, or the weekly check found outdated, is left out.
        steps = [s for n, s in enumerate(g["steps"], 1)
                 if s.get("confirmed", True) and applies(s, region) and not flagged(flags, "guide", g["id"], f"step-{n}")]
        if not steps:
            continue
        bring, cost = ([] if flagged(flags, "guide", g["id"], part) else g[part] for part in ("bring", "cost"))
        text = " ".join([_area(g), f"{g.get('about', g['title_en'])}."]
                        + [f"Bring: {b['en']}." for b in bring]
                        + [f"Step {n}: {s['en']}" for n, s in enumerate(steps, 1)]
                        + [f"Cost: {c['en']}." for c in cost])
        urdu = " ".join(x["ur"] for x in bring + steps + cost)
        title = f"{g['title_en']} {g['title_ur']} "
        found.append(Passage(f"guide:{g['id']}", g["title_en"], text,
                             f"{title * 3} {g['words']} {g['words']} {text} {urdu}",
                             f"guide-{g['id']}.html", list(dict.fromkeys(s["source"] for s in steps)),
                             [i for i in g["offices"] if i in here]))
    for f in load_facts([o["id"] for o in load_help()[0]]):
        if f.get("until", today) < today or flagged(flags, "fact", f["id"]) or not applies(f, region):
            continue
        title = f"{f['title']} "
        text = f"{_area(f)} {f['text']}".strip()
        found.append(Passage(f"fact:{f['id']}", f["title"], text,
                             f"{title * 3} {f['words']} {f['words']} {f['text']}",
                             f["source"], [f["source"]], [i for i in f["offices"] if i in here]))
    for o in offices:
        text = f"{o['name_en']}. It deals with: {o['does_en']}. {_area(o)} To complain: {o['complain_en']}."
        found.append(Passage(f"office:{o['id']}", o["name_en"], text,
                             f"{o['name_en']} {o['name_ur']} {o['words']} {o['words']} {text} "
                             f"{o['does_ur']} {o['complain_ur']}",
                             f"offices.html#{o['id']}", [o["source"]], [o["id"]]))
    for c in contacts:
        text = f"{c['name_en']}. A helpline for: {c['for_en']}. {_area(c)}"
        found.append(Passage(f"helpline:{c['id']}", c["name_en"], text,
                             f"{c['name_en']} {c['name_ur']} {c.get('words', '')} {text} {c['for_ur']}",
                             "index.html#more-title", list(dict.fromkeys(sources(c).values())), helplines=[c["id"]]))
    ready = [h for h in recheck(hospitals, flags) if emergency_ok(h) and applies(h, region)]
    text = ("Hospitals with a confirmed emergency department: "
            + "; ".join(f"{h['name_en']} ({h['kind']}), {h['city_en']}" for h in ready)
            + ". The Emergency page shows the nearest one on a map.")
    found.append(Passage("info:hospitals", "Hospitals", text,
                         "hospital hospitals nearest emergency doctor aspatal haspatal qareeb ہسپتال قریب ڈاکٹر "
                         + text + " ".join(h["name_ur"] for h in ready),
                         "index.html#hospital-title", [ready[0]["emergency_source"]] if ready else []))
    for p in found:
        p.text, used = hide_phones(p.text, names)
        # Whatever number the text mentions must have a card on the page.
        shown = {n for o in offices if o["id"] in p.offices for n in o["phones"]} | set(AT_TOP)
        p.helplines += [c["id"] for c in contacts
                        if c["phone"] in used and c["phone"] not in shown and c["id"] not in p.helplines]
    return found


class Search:
    def __init__(self, found=None, region=None):
        self.passages = found or passages(region=region)
        texts = [p.index for p in self.passages]
        self.rankers = [BM25(texts, words), BM25(texts, letters)]

    def find(self, question, k=8):
        """Best passages first. Ranks are added up, not scores, because the scales differ."""
        total = np.zeros(len(self.passages))
        for ranker in self.rankers:
            scores = ranker.scores(question)
            for rank, i in enumerate(np.argsort(-scores, kind="stable")):
                if scores[i] <= 0:
                    break
                total[i] += 1 / (20 + rank)
        best = [i for i in np.argsort(-total, kind="stable")[:k] if total[i] > 0]
        return [self.passages[i] for i in best]


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    for passage in Search().find(" ".join(sys.argv[1:])):
        print(f"{passage.id:<28} {passage.title}")
