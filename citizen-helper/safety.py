"""Checks that run before and after the AI. None of them use AI."""

import re

from search import plain

# --- before: urgent messages get call buttons at once, with no AI ---------------------

_URGENT = {
    "self_harm": r"""suicide|kill myself|end my life|want to die|khud ?kushi|marna chaht|jeena nahi chaht
        |خودکشی|مرنا چاہت|جینا نہیں چاہت|زندگی ختم کر""",
    "medical": r"""chest pain|heart attack|(can'?t|cannot|can not|not|trouble|difficulty) breath|unconscious|faint(ed|ing)
        |(is|am|are|keeps?|heavily|badly) bleeding|bleeding (a lot|badly|heavily)|having a (stroke|seizure)|swallowed|poison|overdose|chok(ed|ing)|snake ?bite|bitten by a snake
        |electrocuted|drown|(car|road|bike|bus) (crash|accident)|(had|been|was|is) an accident|badly (hurt|injured|burn)|people (are )?(hurt|injured)
        |giving birth|in labou?r
        |be ?hosh|sa+ns nahi|sa+ns nai|seene? me?in dard|chh?ati me?in dard|dil ka daura|kho+n beh|kho+n nikal|zehe?r|zakhmi
        |accident (hua|ho gaya|hogaya)|sa+np ne|doob (raha|rahi|gaya|gayi)|current lag|jal gaya|jal gayi
        |بے ?ہوش|بیہوش|سانس نہیں|سانس رک|سینے میں درد|چھاتی میں درد|دل کا دورہ|خون بہ|خون نکل|زہر|زخمی|حادثہ ہو
        |ایکسیڈنٹ ہو|سانپ نے|ڈوب رہ|ڈوب گ|کرنٹ لگ|جل گیا|جل گئی""",
    "fire": r"""(on|caught|there is a|there'?s a|a|big) fire\b(?! (brigade|department|station|safety|extinguisher|insurance|noc))|house is burning|gas leak|smell(s|ing)? (of )?gas|gas smell|explo(sion|ded)
        |a+g lag|gas (ki )?(smell|boo|bu|badbu)|gas leak|dhama+ka
        |آگ لگ|گیس کی بو|گیس کی بدبو|گیس لیک|دھماکہ""",
    "danger": r"""\bgun\b|\bknife\b|pistol|armed (man|men)|break(ing)? in(to)?\b|robbers? (is|are|in)|(is|are) (attacking|following|beating|hitting|threatening to kill|trying to kill)
        |being (attacked|beaten|robbed|followed|kidnapped)|kidnapped|hostage|raped?\b|kill me
        |\bda+ku|dakait|bando+q|cha+[qk]u\b|ghar me?in ghus|ma+r raha|ma+r rahe|jaan se ma+r|[ai]gh?wa\b|goli (ma+r|chal)|chor (ghus|ghar)
        |ڈاکو|بندوق|پستول|چاقو|گھس آ|گھس گ|مار رہا|مار رہے|جان سے مار|اغوا|گولی مار|گولی چل|چور گھر""",
}
_URGENT = {kind: re.compile(plain(re.sub(r"\n\s*", "", rule))) for kind, rule in _URGENT.items()}


def urgent_kind(question):
    """Return self_harm, medical, fire, danger or None."""
    text = " ".join(plain(question).replace("’", "'").split())
    return next((kind for kind, rule in _URGENT.items() if rule.search(text)), None)


# --- before: private numbers never leave this computer --------------------------------

_PRIVATE = re.compile(r"""
      [\w.+-]+@[\w-]+\.[\w.]+                             # email
    | \bpk\s?\d{2}\s?[a-z]{4}(?:\s?\d){16}               # bank account (IBAN)
    | (?<!\d)\d{5}[\s-]?\d{7}[\s-]?\d(?!\d)               # CNIC
    | (?<!\d)(?:\d[\s-]?){12,18}\d(?!\d)                  # bank card
    | (?<!\d)(?:\+|00)?92[\s-]?\d{2,3}[\s-]?\d{3}[\s-]?\d{4}(?!\d)   # phone with +92
    | (?<!\d)0\d{2,3}[\s-]?\d{3}[\s-]?\d{4}(?!\d)         # phone
    | \b[a-z]{2}\d{7}\b                                   # passport
    | (?<!\d)\d{7,}(?!\d)                                 # any other long number
    """, re.IGNORECASE | re.VERBOSE)
_DIGITS = str.maketrans({chr(base + i): str(i) for base in (0x06F0, 0x0660) for i in range(10)})


def remove_private(question):
    """Return the question without CNIC, phone, bank or passport numbers, and whether any were found."""
    clean, count = _PRIVATE.subn("[removed]", question.translate(_DIGITS))
    return clean, count > 0


# --- language ---------------------------------------------------------------------------

_ROMAN = set("""hai hain ho hun hoon ka ke ki ko se mein me main mera meri mere mujhe kya kyun kaise kaisay kahan kis
kaun kaunsi kab karun karoon karna karwana karne chahiye raha rahi rahe gaya gayi gaye wala wali wale nahi nahin aur
aap apna apni apne hota hoti banwana banta milta milegi kitni kitna kitne liye baad pehle pehli par phir agar jaye
jaen jayen den dein karen karein""".split())


def language(text):
    """en, ur (Urdu script) or roman (Urdu in English letters)."""
    if len(re.findall(r"[\u0600-\u06ff]", text)) > len(re.findall(r"[a-zA-Z]", text)):
        return "ur"
    found = re.findall(r"[a-z]+", text.lower())
    hits = sum(w in _ROMAN for w in found)
    return "roman" if hits >= 2 or (hits == 1 and len(found) <= 4) else "en"


# --- after: the answer must match the passages it used -----------------------------------

_WORDS = dict(one=1, two=2, three=3, four=4, five=5, six=6, seven=7, eight=8, nine=9, ten=10)


def _numbers(text):
    text = plain(text)
    return set(re.findall(r"\d+", text)) | {str(_WORDS[w]) for w in re.findall(r"[a-z]+", text) if w in _WORDS}


_SPELLED = re.compile(plain(r"\b(hundred|thousand|lakh)\b|\b(sau|haza+r|lakh) (rup|rs)|(سو|ہزار|لاکھ) ?روپ"))


# Numbers from 11 up, written as Urdu words before a time, hide from the number check.
_SPELLED_TIME = re.compile(plain(
    r"(گیارہ|بارہ|تیرہ|چودہ|پندرہ|سولہ|بیس|تئیس|تیس|اکتیس|چالیس|پچاس|ساٹھ|سو) (کام کے )?(دن|دنوں|ماہ|سال|صفح)"))
# Names that must be spelt right. The AI sometimes gets one letter wrong.
_NAMES = "محتسب نادرا شناختی پاسپورٹ سرٹیفکیٹ راولپنڈی پولیس شکایت لائسنس رجسٹریشن ایجنسی سائبر آئیسکو".split()


def _misspelt_name(answer):
    """A word that differs from a name by exactly one letter."""
    return next((word for word in set(re.findall(r"[\u0600-\u06ff]+", plain(answer))) for name in map(plain, _NAMES)
                 if len(word) == len(name) and sum(a != b for a, b in zip(word, name)) == 1), None)


def steps_on_lines(answer):
    """Put each step on its own line as "1. ...", whether the AI wrote "1.", "1۔" or "Step 1:"."""
    text, position, cuts = answer.strip(), 0, []
    for n in range(1, 10):
        mark = re.compile(rf"(?:^|(?<=\s))(?:step |مرحلہ )?[{n}{chr(0x06F0 + n)}{chr(0x0660 + n)}][.):۔](?=\s)", re.I)
        found = mark.search(text, position)
        if not found:
            break
        cuts.append((found.start(), found.end(), n))
        position = found.end()
    if len(cuts) == 1 and re.search(r"[.!?:۔]\s*$", text[:cuts[0][0]]):
        return f"{text[:cuts[0][0]].strip()} {text[cuts[0][1]:].strip()}"  # one step needs no number
    if len(cuts) < 2:
        return text
    pieces = [text[:cuts[0][0]].strip()]
    for i, (_, end, n) in enumerate(cuts):
        stop = cuts[i + 1][0] if i + 1 < len(cuts) else len(text)
        pieces.append(f"{n}. {text[end:stop].strip()}")
    return "\n".join(p for p in pieces if p)


# The letter ھ only ever follows these letters. Anything else is a misspelt word.
_BAD_URDU = re.compile("(?<![بپتٹجچدڈرڑکگلمنو])ھ")


def _working_days(answer, source):
    """True if "days" and "working days" were mixed up."""
    answer, source = plain(answer), plain(source)
    said_working = set(re.findall(r"(\d+) ?(?:working|کام کے|kaam ke)", answer))
    said_days = set(re.findall(r"(\d+) ?(?:days?|din|dino|دن|دنوں)\b", answer))
    working = set(re.findall(r"(\d+) working", source))
    days = set(re.findall(r"(\d+) days?", source))
    return bool(said_working - working or (said_days & working) - days)


def problems(answer, used, wanted):
    """What is wrong with an AI answer? An empty list means it may be shown."""
    found = []
    # Step numbers at the start of a line are not facts.
    body = re.sub(r"(?m)^\s*\d+[.)]\s", "", plain(answer))
    unknown = set(re.findall(r"\d+", body)) - _numbers(" ".join(p.text for p in used))
    if unknown:
        found.append(f"These numbers are not in the passages you cited: {', '.join(sorted(unknown))}.")
    if _PRIVATE.search(answer) or re.search(r"https?://|www\.", answer):
        found.append("Do not write phone numbers, emails or web addresses.")
    if _working_days(answer, " ".join(p.text for p in used)):
        found.append('You mixed up "days" and "working days". Copy the passage.')
    if _BAD_URDU.search(answer) or _misspelt_name(answer):
        found.append("Some Urdu words are misspelt. Write simple, correct Urdu.")
    if re.search(r"passage", answer, re.I):
        found.append('Do not mention "passages".')
    if _SPELLED.search(plain(answer)) or _SPELLED_TIME.search(plain(answer)):
        found.append("Write every number in digits, such as 13500 or 15, never in words.")
    if language(answer) != wanted:
        found.append("The answer is in the wrong language.")
    elif wanted == "roman":
        for line in body.splitlines():
            found_words = re.findall(r"[a-z]+", line)
            if len(found_words) >= 6 and not set(found_words) & _ROMAN:
                found.append("Some steps are in English. Write all of them in Roman Urdu.")
                break
    if re.search(r"[^\W\d_a-zA-Z\u0600-\u06ff\u0750-\u077f\ufb50-\ufdff\ufe70-\ufeff]", answer):
        found.append("Use only English letters or Urdu script.")
    return found
