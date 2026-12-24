"""Qarz yozuvini erkin o'zbekcha matndan ajratish (LLMsiz, oddiy qoidalar).

parse("Ali 500k berdim 20.12 gacha", today) -> Entry(tokens=['Ali'], amount=500000,
      cur=None, action='i_gave', due=date(2026,12,20), ...)
Ism qaysi odamga tegishli ekanini core.match_person hal qiladi (bazadagi odamlar bilan).
"""
import calendar
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

APOS = "‘’ʻʼ`´"
W = r"(?<![\w'])"          # so'z boshi (apostrof ham harf hisoblanadi)
E = r"(?![\w'])"           # so'z oxiri


def norm(s: str) -> str:
    for a in APOS:
        s = s.replace(a, "'")
    return s.replace(" ", " ").replace("−", "-").replace("–", "-").replace("—", "-")


# ---------- son so'zlari: "besh yuz ming" -> 500000, "bir yarim mln" -> 1500000
NUMW = {"bir": 1, "ikki": 2, "uch": 3, "to'rt": 4, "besh": 5, "olti": 6, "yetti": 7, "sakkiz": 8,
        "to'qqiz": 9, "o'n": 10, "yigirma": 20, "o'ttiz": 30, "qirq": 40, "ellik": 50,
        "oltmish": 60, "yetmish": 70, "sakson": 80, "to'qson": 90, "yuz": 100, "yarim": 0,
        "ming": 1000, "million": 10**6, "mln": 10**6, "milliard": 10**9, "mlrd": 10**9}
_NUMRUN = re.compile(W + r"(?:(?:" + "|".join(sorted(NUMW, key=len, reverse=True)) + r")" + E + r"\s*)+")


def _numrun(m):
    words = m.group(0).split()
    if words[0] in ("ming", "million", "mln", "milliard", "mlrd"):
        return m.group(0)            # "500 ming" dagi birlik — tegmaymiz
    total, cur = Decimal(0), Decimal(0)
    for w in words:
        v = NUMW[w]
        if w == "yarim":
            cur += Decimal("0.5")
        elif v == 100:
            cur = (cur or 1) * 100
        elif v >= 1000:
            total += (cur or 1) * v
            cur = Decimal(0)
        else:
            cur += v
    val = total + cur
    s = str(val.normalize()) if val != val.to_integral() else str(int(val))
    return s + " "


# ---------- sanalar
MONTHS = {"yanvar": 1, "fevral": 2, "mart": 3, "aprel": 4, "may": 5, "iyun": 6, "iyul": 7,
          "avgust": 8, "sentabr": 9, "sentyabr": 9, "oktabr": 10, "oktyabr": 10, "noyabr": 11, "dekabr": 12}
MON_RE = "|".join(sorted(MONTHS, key=len, reverse=True))
GACHA = r"(?:\s*-?\s*(?:gacha|ga\s+qadar|ga|da))?"
UNIT_AHEAD = r"(?!\s*(?:\$|k" + E + r"|ming|mln|million|mlrd|m" + E + r"|dollar|dollor|usd|so'm|som" + E + r"|sum" + E + "))"

R_ABS = re.compile(W + r"(\d{1,2})[./](\d{1,2})(?:[./](\d{2}|\d{4}))?" + r"(?![\d.,])" + UNIT_AHEAD + r"(\s*-?\s*gacha)?" + GACHA)
R_MONTH = re.compile(W + r"(\d{1,2})\s*-?\s*(" + MON_RE + r")[a-z']*" + GACHA)
R_MONTH_END = re.compile(W + r"(" + MON_RE + r")[a-z']*\s+oxir[a-z']*" + E)
R_REL = re.compile(W + r"(\d+)\s*(kun|hafta|oy)(?:ga|dan\s+keyin|da|ichida|lik|gacha)?" + E)
R_WORD = re.compile(W + r"(ertaga|indinga|hafta\s+oxir[a-z']*|oy\s+oxir[a-z']*|yil\s+oxir[a-z']*|bugun|kecha)" + E)


def add_months(d: date, n: int) -> date:
    m = d.month - 1 + n
    y, m = d.year + m // 12, m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def _fix_year(d: date, today: date, past: bool) -> date:
    if past and d > today:
        return d.replace(year=d.year - 1)
    if not past and d < today:
        return d.replace(year=d.year + 1)
    return d


def _safe_date(y, m, d):
    try:
        return date(y, m, d)
    except ValueError:
        return None


def find_dates(s: str, today: date):
    """Matndan sanalarni topib olib tashlaydi. Qaytaradi: (qolgan matn, muddat, yozuv sanasi)."""
    due = opdate = None
    spans = []

    def free(m):
        a, b = m.span()
        return all(b <= x or a >= y for x, y in spans)

    def put(m, d, is_op):
        nonlocal due, opdate
        if is_op:
            opdate = opdate or d
        else:
            due = due or d
        spans.append(m.span())

    for m in R_WORD.finditer(s):
        w = m.group(1)
        if w == "ertaga":
            due = due or today + timedelta(days=1)
        elif w == "indinga":
            due = due or today + timedelta(days=2)
        elif w.startswith("hafta"):
            due = due or today + timedelta(days=(6 - today.weekday()) or 7)
        elif w.startswith("oy"):
            due = due or date(today.year, today.month, calendar.monthrange(today.year, today.month)[1])
        elif w.startswith("yil"):
            due = due or date(today.year, 12, 31)
        elif w == "kecha":
            opdate = opdate or today - timedelta(days=1)
        spans.append(m.span())
    for m in R_MONTH_END.finditer(s):
        if not free(m):
            continue
        mo = MONTHS[m.group(1)]
        y = today.year + (1 if mo < today.month else 0)
        due = due or date(y, mo, calendar.monthrange(y, mo)[1])
        spans.append(m.span())
    for m in R_REL.finditer(s):
        if not free(m):
            continue
        n, u = int(m.group(1)), m.group(2)
        if n > 400:
            continue
        d = today + timedelta(days=n) if u == "kun" else today + timedelta(weeks=n) if u == "hafta" else add_months(today, n)
        due = due or d
        spans.append(m.span())
    for m in R_MONTH.finditer(s):
        d = _safe_date(today.year, MONTHS[m.group(2)], int(m.group(1)))
        if d and free(m):
            gacha = "gacha" in m.group(0) or "qadar" in m.group(0)
            is_op = s[:m.start()].strip(" +-") == "" and not gacha
            put(m, _fix_year(d, today, past=is_op), is_op)
    for m in R_ABS.finditer(s):
        dd, mm, yy = int(m.group(1)), int(m.group(2)), m.group(3)
        gacha = bool(m.group(4)) or "gacha" in m.group(0) or "qadar" in m.group(0)
        if not yy and len(m.group(2)) == 1 and not gacha:
            continue                   # "1.5" — bu summa
        y = (2000 + int(yy) if len(yy) == 2 else int(yy)) if yy else today.year
        d = _safe_date(y, mm, dd)
        if not d or not free(m):
            continue
        is_op = s[:m.start()].strip(" +-") == "" and not gacha
        put(m, d if yy else _fix_year(d, today, past=is_op), is_op)
    for a, b in sorted(spans, reverse=True):
        s = s[:a] + " " + s[b:]
    return s, due, opdate


# ---------- summa
R_AMT = re.compile(
    r"(?<![\w.,])(?P<pre>\$)?\s*(?P<num>\d{1,3}(?:[ ,]\d{3})+(?:\.\d+)?|\d+(?:[.,]\d+)?)"
    r"\s*(?P<unit>mlrd|milliard|mln|million|millon|ming|k|m)?(?![a-z'])\.?"
    r"\s*(?P<cur>\$|dollar[a-z]*|dollor[a-z]*|doller[a-z]*|usd|y\.?e\.?(?![a-z])|u\.?e\.?(?![a-z])|so'm[a-z]*|som(?![a-z])|sum(?![a-z])|uzs)?")
UNIT = {"k": 1000, "ming": 1000, "m": 10**6, "mln": 10**6, "million": 10**6, "millon": 10**6,
        "mlrd": 10**9, "milliard": 10**9}


def _num(raw: str, has_unit: bool) -> Decimal:
    raw = raw.strip()
    if re.fullmatch(r"\d{1,3}(?:[ ,]\d{3})+(?:\.\d+)?", raw) and not (has_unit and "," in raw and " " not in raw):
        raw = raw.replace(" ", "").replace(",", "")
    return Decimal(raw.replace(" ", "").replace(",", "."))


# ---------- bo'lib to'lash: "6 oyga bo'lib", "har oy 25 da", "oyiga 200$ dan"
_AMT = R_AMT.pattern[len(r"(?<![\w.,])"):]
TOLA = r"to'?la(?:sh|y)[a-z']*"
R_PTRIG = re.compile(W + r"(?:bo'?li[bp](?:[\s-]+bo'?li[bp])?|qismlab|qismma[\s-]*qism|ras+rochka[a-z']*|"
                     r"muddatli\s+to'?lov[a-z']*|oyma[\s-]*oy)" + E + r"(?!\s+(?:qol|tur|ket|chiq))")
R_PHAR = re.compile(W + r"(?:har\s+(?:oy|hafta)[a-z']*|oyma[\s-]*oy|" + TOLA + r"|qismlab|ras+rochka[a-z']*)" + E)
R_PHAROY = re.compile(W + r"(?:har\s+(?:oy|hafta)[a-z']*|oyiga|haftasiga)" + E)
R_PN = re.compile(W + r"(\d{1,2}(?:\.5)?)\s*-?\s*(?:ta\s+)?(oy|hafta|yil|marta|qism|bo'?lak|to'?lov)[a-z']*"
                  r"(?:\s+(?:ichida|davomida))?" + E)
R_PDAY = re.compile(W + r"(?:har\s+)?oy(?:ning|ni|da)?\s+(\d{1,2})(?![\d.,])" + UNIT_AHEAD + r"(?!\s*-?\s*dan)"
                    r"\s*(?:-?\s*(?:sana[a-z']*|chislo[a-z']*|chi(?:si)?(?:da|ga)?|si(?:da|ga)?|da|ga|kun[a-z']*))?" + E)
R_PDAY2 = re.compile(W + r"(\d{1,2})\s*-?\s*(?:sana[a-z']*|chislo[a-z']*)" + E)
R_PPER = re.compile(W + r"(?:har\s+(?:oy|hafta)(?:da|siga|iga)?|oyiga|oyida|haftasiga)\s+" + _AMT + r"(?:\s*-?\s*dan)?" + E)
R_PPER2 = re.compile(r"(?<![\w.,])" + _AMT + r"\s*-?\s*dan" + E)
R_PFILL = re.compile(W + r"(?:har\s+(?:oy|hafta)[a-z']*|oyiga|oyida|haftasiga|" + TOLA + r"|shart[a-z']*(?:\s+bilan)?|teng|"
                     r"birinchi(?:si)?|boshla[a-z']*|oxirgi(?:si)?|sana[a-z']*|to'?lov[a-z']*|muddat[a-z']*|"
                     r"shu\s+(?:kun|sana)[a-z']*|oy|oylik|dan)" + E)


def _amt_val(m):
    """R_AMT mosligidan (summa, valyuta yoki None, birlik)."""
    unit = (m.group("unit") or "").lower()
    val = _num(m.group("num"), bool(unit)) * UNIT.get(unit, 1)
    c = ((m.group("cur") or "") + (m.group("pre") or "")).lower()
    return val, (("USD" if "$" in c or c.startswith(("dol", "usd", "y", "u.", "ue")) else "UZS") if c else None), unit


def find_plan(s: str, force=False):
    """Bo'lib to'lash shartini topib olib tashlaydi. Qaytaradi: (qolgan matn, shart yoki None).
    shart: n (nechta), unit (oy|hafta), day (oyning kuni), per/per_cur (har safargi summa), start (sana = birinchi to'lov)."""
    trig = R_PTRIG.search(s)
    if not (trig or force or R_PHAROY.search(s)):
        return s, None
    s = re.sub(r"(ming|mln|million|so'm)dan" + E, r"\1 dan", s)
    trig = R_PTRIG.search(s)
    sp = {"n": None, "unit": "oy", "day": None, "per": None, "per_cur": None, "first": None, "last": None,
          "start": bool(re.search(W + r"(?:birinchi|boshla)", s))}
    spans = [trig.span()] if trig else []

    def free(m):
        return all(m.end() <= a or m.start() >= b for a, b in spans)

    for rx in (R_PDAY, R_PDAY2):
        m = rx.search(s)
        if m and free(m) and 1 <= int(m.group(1)) <= 31 and not sp["day"]:
            sp["day"] = int(m.group(1))
            spans.append(m.span())
    if force or len([m for m in R_AMT.finditer(s) if m.group("unit") or m.group("cur") or m.group("pre")
                     or _num(m.group("num"), False) >= 32]) >= 2:         # yagona summa — bu qarzning o'zi
        for m in (*R_PPER.finditer(s), *R_PPER2.finditer(s)):
            val, cur, u = _amt_val(m)
            if not free(m) or val <= 0 or (not u and not cur and re.fullmatch(r"\d{1,2}\.\d{1,2}", m.group("num"))):
                continue                                               # "25.01 dan" — sana
            sp.update(per=val, per_cur=cur, per_unsure=not u and cur is None and val < 1000)
            if "hafta" in m.group(0):
                sp["unit"] = "hafta"
            spans.append(m.span())
            break
    for m in R_PN.finditer(s):
        n = round(float(m.group(1)) * (12 if m.group(2) == "yil" else 1))
        if free(m) and n >= 1:
            sp["n"] = n
            if m.group(2) == "hafta":
                sp["unit"] = "hafta"
            spans.append(m.span())
            break
    if force and not sp["n"] and not sp["per"]:                         # "200$" — har safargi summa
        m = next((m for m in R_AMT.finditer(s) if free(m) and (m.group("unit") or m.group("cur") or m.group("pre"))), None)
        if m:
            sp["per"], sp["per_cur"], _ = _amt_val(m)
            spans.append(m.span())
    if not (sp["n"] or sp["per"] or sp["day"] or (trig and R_PHAR.search(s)) or force):
        return s, None
    for a, b in sorted(spans, reverse=True):
        s = s[:a] + " " + s[b:]
    return R_PFILL.sub(" ", s), sp


# ---------- fe'llar (tartib muhim: uzunrog'i oldin)
VERBS = [
    ("i_returned", r"qaytarib\s+berdim|qaytardim|to'lab\s+berdim|to'ladim|uzdim"),
    ("they_returned", r"qaytarib\s+berdi|qaytib\s+berdi|qaytardi|qaytargan|to'lab\s+berdi|to'ladi|to'lagan|uzdi"),
    ("i_gave", r"qarz\s+berdim|berib\s+turdim|berib\s+yubordim|tashlab\s+berdim|berganman|berdim|tashladim|o'tkazdim|jo'natdim|yubordim"),
    ("i_took", r"qarz\s+oldim|olib\s+turdim|olganman|oldim|qarzdorman|qarzman|qarzim\s+bor"),
    ("they_gave", r"qarz\s+bergan|qarz\s+berdi|berib\s+turdi|bergan|berdi|tashladi|o'tkazdi|jo'natdi|yubordi"),
    ("they_took", r"qarz\s+olgan|qarz\s+oldi|olib\s+turdi|olib\s+ketdi|olgan|oldi|qarzdor|menga\s+qarz"),
    ("remain", r"qoldi|qolgan|qoldiq|qolyapti"),
]
R_VERBS = [(a, re.compile(W + "(?:" + p + ")" + E)) for a, p in VERBS]

FILLER = {"men", "menga", "mendan", "meni", "qarz", "qarzga", "edim", "edi", "ekan", "pul", "pulni",
          "summa", "so'm", "som", "sum", "dan", "ga", "va", "deb", "hammasi", "jami"}
HONOR = {"aka", "opa", "uka", "singil", "xola", "amaki", "domla", "tog'a", "buva", "momo", "aya",
         "hoji", "akam", "opam", "ukam", "bratan", "brat", "ota", "ona", "ustoz", "kelin", "qudam"}


def strip_suffix(tok: str):
    """'Aliga' -> ('Ali','to'), 'Alidan' -> ('Ali','from'), 'Farrukka'->('Farruk','to')."""
    t = tok.replace("'", "") if tok.endswith(("'ga", "'dan", "'ning")) else tok
    low = t.lower()
    for suf, hint, keep in (("ning", None, 0), ("niki", None, 0), ("dan", "from", 0), ("kka", "to", 1),
                            ("qqa", "to", 1), ("ga", "to", 0)):
        if low.endswith(suf) and len(low) - len(suf) + keep >= 2:
            return t[:len(t) - len(suf) + keep], hint
    return t, None


@dataclass
class Entry:
    raw: str
    tokens: list = field(default_factory=list)   # ism + izoh so'zlari (asl yozilishi)
    amount: Decimal | None = None
    cur: str | None = None                       # 'UZS' | 'USD' | None (yozilmagan)
    unsure_amount: bool = False                  # "Ali 300 berdim" — 300 ming? $300?
    action: str | None = None                    # VERBS kaliti
    sign: str | None = None                      # '+' | '-'
    due: date | None = None
    opdate: date | None = None
    plan: dict | None = None                     # bo'lib to'lash sharti (find_plan); sanalari core.build_plan da


def parse(text: str, today: date) -> Entry:
    e = Entry(raw=text.strip())
    s = norm(text).strip()
    if s[:1] in "+-":
        e.sign, s = s[0], s[1:].strip()
    low = s.lower()
    low = _NUMRUN.sub(_numrun, low)
    # asl harflarni saqlash uchun: low ustida ishlaymiz, ism uchun keyin asl so'zlarni qaytaramiz
    low, e.plan = find_plan(low)
    low, e.due, e.opdate = find_dates(low, today)
    if e.plan and e.due:                     # "25.06 gacha" — oxirgi to'lov, "25.01 dan boshlab" — birinchisi
        e.plan["first" if e.plan["start"] else "last"], e.due = e.due, None
    best = None
    for m in R_AMT.finditer(low):
        try:
            val, cur, unit = _amt_val(m)
        except InvalidOperation:
            continue
        if val <= 0:
            continue
        score = (2 if (unit or cur) else 0, val)
        if best is None or score > best[0]:
            best = (score, m, val, cur, unit)
    if best:
        _, m, val, cur, unit = best
        e.amount, e.cur = val, cur
        e.unsure_amount = (not unit and cur is None and val < 1000)
        low = low[:m.start()] + " " + low[m.end():]
    for act, rx in R_VERBS:
        mv = rx.search(low)
        if mv:
            e.action = act
            low = low[:mv.start()] + " " + low[mv.end():]
            break
    # asl matndagi so'zlar (katta-kichik harf) — kichik harfli qolgan so'zlar tartibida
    orig = {w.lower().strip("+-.,;:!?()\"«»"): w.strip("+-.,;:!?()\"«»") for w in norm(text).split()}
    words = [w.strip(".,;:!?()\"«»-") for w in low.split()]
    e.tokens = [orig.get(w, w) for w in words if w and w not in FILLER and not re.fullmatch(r"[\W_]+", w)]
    return e


def name_guess(tokens):
    """Yangi odam uchun ism: 1-so'z (+ 'aka' kabi yoki bosh harfli familiya). -> (ism, hint, ishlatilgan so'zlar soni)."""
    if not tokens:
        return None, None, 0
    parts, n = [tokens[0]], 1
    if len(tokens) > 1:
        t1, _ = strip_suffix(tokens[1])
        if t1.lower() in HONOR or (tokens[1][:1].isupper() and tokens[1].replace("'", "").isalpha()):
            parts.append(tokens[1])
            n = 2
    last, hint = strip_suffix(parts[-1])
    parts[-1] = last
    name = " ".join(parts)
    return name[:1].upper() + name[1:], hint, n


def parse_due_only(text: str, today: date):
    """Faqat sana yozilganda (muddat kiritish holati)."""
    s = norm(text).strip().lower()
    _, due, opdate = find_dates(s + " gacha" if re.fullmatch(r"\d{1,2}[./]\d{1,2}(?:[./]\d{2,4})?", s) else s, today)
    return due or opdate


# ---------- o'zimdagi pul: "naqd 500$", "menda 500$ va 2 mln bor", "kirim 200$ oylik", "naqd -50k bozor"
R_CASH = re.compile(W + r"(?:naq[dt](?:im|da|imda)?|pulim|menda(?:gi)?|o'?zimda(?:gi)?|cho'?nta(?:k|g)[a-z']*|hamyon[a-z']*|"
                    r"qo'?limda(?:gi)?|yonimda(?:gi)?|(?:kassa|karta)(?:m|(?:m?da(?:gi)?))?|hisobimda(?:gi)?|balans(?:im|imda)?)" + E)
R_INOUT = re.compile(r"^(?:(kirim|tushum)|(chiqim|xarajat|rasxod))" + E)
CASH_FILL = {"hozir", "bor", "qoldi", "qolgan", "turibdi", "pul", "pulim", "jami", "va", "hammasi", "da", "mening", "esa",
             "ham", "naqd", "dollar", "so'm", "som", "sum", "shaxsiy", "o'z", "oz", "umumiy", "bo'ldi", "boldi", "ga", "o'zgardi", "ozgardi"}


def parse_cash(text: str, force=None):
    """O'zidagi pul haqidagi yozuv: (amal, [(summa, valyuta|None, noaniq)], izoh) yoki None.
    amal: set (hozir shuncha bor) / in (kirim) / out (chiqim). force — tugmadan keyin faqat summa yozilganda."""
    raw = norm(text).strip()
    s = _NUMRUN.sub(_numrun, raw.lower())
    act, io = force or "set", R_INOUT.search(s)
    if io:
        act, s = "in" if io.group(1) else "out", s[io.end():]
    elif not force and not R_CASH.search(s):
        return None
    starts = bool(io or force or R_CASH.match(s))
    s = R_CASH.sub(" ", s).strip()
    if act == "set" or force:
        m = re.match(r"([+-])\s*(?=[\d$])", s)
        if m:
            act, s = ("in" if m.group(1) == "+" else "out"), s[m.end():]
    amounts, spans = [], []
    for m in R_AMT.finditer(s):
        try:
            val, cur, unit = _amt_val(m)
        except InvalidOperation:
            continue
        amounts.append((val, cur, not unit and cur is None and 0 < val < 1000))
        spans.append(m.span())
        if act != "set":
            break                                        # kirim/chiqimda bitta summa, qolgani izoh
    for a, b in reversed(spans):
        s = s[:a] + " " + s[b:]
    orig = {w.lower().strip(".,;:!?"): w.strip(".,;:!?") for w in raw.split()}
    words = [w for w in (w.strip(".,;:!?+-=") for w in s.split()) if w and w not in CASH_FILL]
    if not amounts or (act == "set" and words) or (act != "set" and not starts) or (act != "set" and not amounts[0][0]):
        return None                                      # "menda Alining 500$ bor" — bu qarz yozuvi, naqd emas
    return act, amounts, " ".join(orig.get(w, w) for w in words)[:100] or None


# kurs: "kurs 12000", "kursi 12 000 dan", "1$ = 12000", "12000 kursda"
_RN = r"(?<![\d.,])(\d{1,3}(?:[ .,]\d{3})+(?!\d)|\d+(?:[.,]\d+)?)\s*(ming|k)?(?![a-z'])\s*(?:so'm|som|sum)?"
_RS = r"(?:\s*(?:dan|da|ga|bo'?yicha|bilan|hisobida|deb|bo'?lsin|qil[a-z']*|qo'?y[a-z']*|hisobla[a-z']*)" + E + ")*"
R_RATE = [re.compile(x) for x in (
    W + r"(?:dollar\s+)?(?:kurs|курс)(?:i|im|ni|ini|imni)?\s*[:=-]?\s*(?:1\s*(?:\$|dollar)\s*[:=-]?\s*)?" + _RN + _RS,
    r"(?<![\d.,])(?:1\s*(?:\$|dollar|usd)|\$\s*1)\s*[:=-]\s*" + _RN + _RS,
    _RN + r"\s*(?:dan\s+|lik\s+|li\s+)?kurs(?:i|da|dan|ida|idan)?(?:\s+(?:bilan|bo'?yicha))?" + E)]


def _rate_num(num, ming):
    n = num.replace(" ", "")
    v = float(re.sub(r"[.,]", "", n) if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", n) else n.replace(",", "."))
    return v * 1000 if ming or v < 1000 else v


def parse_rate(text: str, force=False):
    """Butun gap kurs haqida bo'lsa: ("set", son) | ("mb", None) | ("show", None), aks holda None. force — kurs so'ralgandan keyin."""
    s = norm(text).lower().strip(" .!?")
    if re.fullmatch(r"(?:dollar\s+)?(?:kurs|курс)(?:i|im)?", s):
        return "show", None
    if re.fullmatch(r"(?:(?:kurs|курс)[a-z]*\s*[:=-]?\s*)?(?:mb|markaziy bank|markaziy|bank|avto)(?:\s+kursi?)?", s) and (force or "k" in s and "urs" in s):
        return "mb", None
    for rx in R_RATE + ([re.compile(_RN + _RS)] if force else []):
        m = rx.fullmatch(s)
        if m:
            return "set", _rate_num(*m.groups())
    return None


def parse_own(text: str, force=None):
    """O'zidagi pul, shu gapda kurs ham bo'lishi mumkin: "o'zimdagi pul 12 mln kurs 12000 dan" -> (parse_cash natijasi, kurs) yoki None."""
    raw = norm(text)
    for rx in R_RATE:
        m = rx.search(raw.lower())
        cash = parse_cash((raw[:m.start()] + " " + raw[m.end():]).strip(" ,;"), force) if m else None
        if cash:
            return cash, _rate_num(*m.groups())
    cash = parse_cash(text, force)
    return (cash, None) if cash else None


def parse_plan_only(text: str, today: date):
    """Faqat bo'lish sharti yozilganda: "6", "6 oy", "10 oyga har oy 5 da", "oyiga 200$ dan"."""
    s = _NUMRUN.sub(_numrun, norm(text).strip().lower()).strip()
    if re.fullmatch(r"\d{1,2}", s):
        s += " oy"
    s, sp = find_plan(s, force=True)
    _, due, _ = find_dates("x " + s, today)
    if due:
        sp["first" if sp["start"] else "last"] = due
    return sp if (sp["n"] or sp["per"] or due) else None
