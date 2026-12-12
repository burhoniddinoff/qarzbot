"""Baza va hisob-kitob. Summalar butun son: so'm -> so'm, dollar -> sent.

Qoldiq (bir odam, bir valyuta) = berdim - qaytardi - oldim + qaytardim
  > 0 -> u sizga qarz (haqingiz),  < 0 -> siz unga qarzsiz.
Har jadvalda user_id bor: keyin boshqalar ham o'z daftarini yuritadi.
"""
import difflib
import json
import sqlite3
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal

from parse import name_guess, parse, strip_suffix

TZ = timezone(timedelta(hours=5))          # Toshkent, yozgi vaqt yo'q
CURS = ("UZS", "USD")
SIGN = {"lend": 1, "i_repaid": 1, "borrow": -1, "repaid": -1}


def now():
    return datetime.now(TZ)


def today():
    return now().date()


SCHEMA = """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT, username TEXT, allowed INTEGER DEFAULT 0,
  is_admin INTEGER DEFAULT 0, remind_hour INTEGER DEFAULT 9, created TEXT, requested TEXT);
CREATE TABLE IF NOT EXISTS people(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, name TEXT NOT NULL,
  phone TEXT, tg_id INTEGER, note TEXT, due TEXT, due_stage TEXT, created TEXT, deleted TEXT);
CREATE TABLE IF NOT EXISTS ops(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, person_id INTEGER NOT NULL,
  kind TEXT NOT NULL, amount INTEGER NOT NULL, cur TEXT NOT NULL, day TEXT NOT NULL, due TEXT, note TEXT,
  photo TEXT, src TEXT, grp TEXT, new_person INTEGER DEFAULT 0, created TEXT, deleted TEXT, confirmed TEXT);
CREATE INDEX IF NOT EXISTS ops_up ON ops(user_id, person_id);
CREATE TABLE IF NOT EXISTS log(id INTEGER PRIMARY KEY, ts TEXT, user_id INTEGER, action TEXT, ref INTEGER, data TEXT);
CREATE TABLE IF NOT EXISTS rates(day TEXT, cur TEXT, rate REAL, PRIMARY KEY(day, cur));
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
"""


# ---------- pul
def to_minor(amount: Decimal, cur: str) -> int:
    q = amount * 100 if cur == "USD" else amount
    return int(q.quantize(Decimal(1), ROUND_HALF_UP))


def fmt(minor: int, cur: str, sign=False) -> str:
    v = abs(minor)
    if cur == "USD":
        whole, cents = divmod(v, 100)
        s = "$" + f"{whole:,}".replace(",", " ") + (f".{cents:02d}" if cents else "")
    else:
        s = f"{v:,}".replace(",", " ") + " so'm"
    if sign and minor:
        s = ("+" if minor > 0 else "−") + s
    return s


def fmt_short(minor: int, cur: str) -> str:
    v = abs(minor)
    if cur == "USD":
        return "$" + f"{round(v / 100):,}".replace(",", " ")
    if v >= 10**6:
        return f"{v / 10**6:.1f}".rstrip("0").rstrip(".").replace(".", ",") + " mln"
    if v >= 1000:
        return f"{round(v / 1000)} ming"
    return f"{v} so'm"


def dative(name: str) -> str:
    last = name[-1:].lower()
    return name + ("ka" if last == "k" else "qa" if last == "q" else "ga")


def dfmt(d) -> str:
    if isinstance(d, str):
        d = date.fromisoformat(d)
    return d.strftime("%d.%m.%Y")


def days_left(d) -> int:
    if isinstance(d, str):
        d = date.fromisoformat(d)
    return (d - today()).days


def days_word(d) -> str:
    n = days_left(d)
    return f"{n} kun qoldi" if n > 0 else "bugun" if n == 0 else f"{-n} kun o'tdi"


def due_stage(days: int):
    """Eslatma bosqichi: muddatdan 3 kun oldin, kuni, ertasi, keyin har hafta."""
    if days > 3:
        return None
    if days > 0:
        return "m3"
    if days == 0:
        return "d0"
    if days > -7:
        return "p1"
    return f"p{7 * (-days // 7)}"


KIND = {"lend": "⬆️ Siz berdingiz", "borrow": "⬇️ Siz oldingiz", "repaid": "↩️ {n} qaytardi",
        "i_repaid": "↪️ Siz qaytardingiz"}


def kind_text(kind, name):
    return KIND[kind].replace("{n}", name)


def decide(action, sign, hint, bal: int):
    """Yozuv turini aniqlash. bal — shu valyutadagi hozirgi qoldiq (>0 u sizga qarz)."""
    if action == "i_returned":
        return "i_repaid"
    if action == "they_returned":
        return "repaid"
    if action in ("i_gave", "they_took") or (action is None and (sign == "+" or (sign is None and hint == "to"))):
        return "i_repaid" if bal < 0 and sign != "+" else "lend"
    if action in ("i_took", "they_gave") or (action is None and (sign == "-" or (sign is None and hint == "from"))):
        return "repaid" if bal > 0 and sign != "-" else "borrow"
    return None


def bal_lines(name, b: dict):
    out = []
    for cur in CURS:
        v = b.get(cur, 0)
        if v > 0:
            out.append(f"🟢 {name} sizga <b>{fmt(v, cur)}</b> qarz")
        elif v < 0:
            out.append(f"🔴 Siz {dative(name)} <b>{fmt(-v, cur)}</b> qarzsiz")
    return out or ["⚪ Hisob yopiq — hech kim qarz emas"]


def bal_short(b: dict) -> str:
    return " + ".join(fmt_short(b[c], c) for c in CURS if b.get(c))


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)

    def q(self, sql, *a):
        return self.db.execute(sql, a).fetchall()

    def one(self, sql, *a):
        return self.db.execute(sql, a).fetchone()

    def x(self, sql, *a):
        return self.db.execute(sql, a).lastrowid

    def log(self, uid, action, ref=None, data=None):
        self.x("INSERT INTO log(ts,user_id,action,ref,data) VALUES(?,?,?,?,?)", now().isoformat(timespec="seconds"),
               uid, action, ref, json.dumps(data, ensure_ascii=False, default=str) if data is not None else None)

    def meta(self, k, v=None):
        if v is None:
            r = self.one("SELECT v FROM meta WHERE k=?", k)
            return r["v"] if r else None
        self.x("INSERT OR REPLACE INTO meta(k,v) VALUES(?,?)", k, str(v))

    # ---------- foydalanuvchilar
    def user(self, uid):
        return self.one("SELECT * FROM users WHERE id=?", uid)

    def upsert_user(self, uid, name, username, allowed=None, admin=None):
        if not self.user(uid):
            self.x("INSERT INTO users(id,name,username,created) VALUES(?,?,?,?)", uid, name, username,
                   now().isoformat(timespec="seconds"))
        else:
            self.x("UPDATE users SET name=?, username=? WHERE id=?", name, username, uid)
        if allowed is not None:
            self.x("UPDATE users SET allowed=? WHERE id=?", int(allowed), uid)
        if admin is not None:
            self.x("UPDATE users SET is_admin=? WHERE id=?", int(admin), uid)

    def users_allowed(self):
        return self.q("SELECT * FROM users WHERE allowed=1")

    # ---------- odamlar
    def people(self, uid, deleted=False):
        return self.q("SELECT * FROM people WHERE user_id=? AND deleted IS " + ("NOT NULL" if deleted else "NULL")
                      + " ORDER BY name COLLATE NOCASE", uid)

    def person(self, uid, pid):
        return self.one("SELECT * FROM people WHERE id=? AND user_id=?", pid, uid)

    def add_person(self, uid, name):
        pid = self.x("INSERT INTO people(user_id,name,created) VALUES(?,?,?)", uid, name.strip()[:64],
                     now().isoformat(timespec="seconds"))
        self.log(uid, "person_add", pid, name)
        return pid

    def rename(self, uid, pid, name):
        old = self.person(uid, pid)["name"]
        self.x("UPDATE people SET name=? WHERE id=? AND user_id=?", name.strip()[:64], pid, uid)
        self.log(uid, "person_rename", pid, [old, name])

    def delete_person(self, uid, pid, restore=False):
        ts = None if restore else now().isoformat(timespec="seconds")
        self.x("UPDATE people SET deleted=? WHERE id=? AND user_id=?", ts, pid, uid)
        self.log(uid, "person_restore" if restore else "person_delete", pid)

    def set_due(self, uid, pid, due):
        self.x("UPDATE people SET due=?, due_stage=NULL WHERE id=? AND user_id=?",
               due.isoformat() if due else None, pid, uid)
        self.log(uid, "due", pid, due)

    # ---------- yozuvlar
    def add_op(self, uid, pid, kind, minor, cur, day=None, due=None, note=None, photo=None, src=None, grp=None,
               new_person=0):
        oid = self.x("INSERT INTO ops(user_id,person_id,kind,amount,cur,day,due,note,photo,src,grp,new_person,created)"
                     " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", uid, pid, kind, minor, cur, (day or today()).isoformat(),
                     due.isoformat() if due else None, note, photo, src, grp, new_person,
                     now().isoformat(timespec="seconds"))
        self.log(uid, "op_add", oid, [pid, kind, minor, cur, src])
        if due:
            self.set_due(uid, pid, due)
        self._auto_due(uid, pid)
        return oid

    def op(self, uid, oid):
        return self.one("SELECT * FROM ops WHERE id=? AND user_id=?", oid, uid)

    def undo(self, uid, oid, redo=False):
        o = self.op(uid, oid)
        if not o:
            return None
        self.x("UPDATE ops SET deleted=? WHERE id=?", None if redo else now().isoformat(timespec="seconds"), oid)
        self.log(uid, "op_redo" if redo else "op_undo", oid)
        live = self.one("SELECT COUNT(*) c FROM ops WHERE person_id=? AND deleted IS NULL", o["person_id"])["c"]
        if self.one("SELECT 1 FROM ops WHERE person_id=? AND new_person=1", o["person_id"]):
            self.delete_person(uid, o["person_id"], restore=live > 0)
        self._auto_due(uid, o["person_id"])
        return o

    def undo_grp(self, uid, grp, redo=False):
        ops = self.q("SELECT id FROM ops WHERE user_id=? AND grp=?", uid, grp)
        for o in ops:
            self.undo(uid, o["id"], redo)
        return len(ops)

    def edit_op(self, uid, oid, **f):
        """Yozuvni tahrirlash (Mini App). f: kind, amount, cur, day, note."""
        o = self.op(uid, oid)
        if not o:
            return None
        old = {k: o[k] for k in f}
        sets = ", ".join(f"{k}=?" for k in f)
        self.x(f"UPDATE ops SET {sets} WHERE id=? AND user_id=?", *f.values(), oid, uid)
        self.log(uid, "op_edit", oid, {"old": old, "new": f})
        self._auto_due(uid, o["person_id"])
        return self.op(uid, oid)

    def kind_sums(self, uid):
        """{pid: {cur: {kind: summa}}} — progress (qancha qaytgani) uchun."""
        out = {}
        for r in self.q("SELECT person_id, cur, kind, SUM(amount) s FROM ops WHERE user_id=? AND deleted IS NULL "
                        "GROUP BY person_id, cur, kind", uid):
            out.setdefault(r["person_id"], {}).setdefault(r["cur"], {})[r["kind"]] = r["s"]
        return out

    def months(self, uid, n=12):
        """Oxirgi n oy: berganim (lend+i_repaid) va olganim (borrow+repaid), valyuta bo'yicha."""
        rows = self.q("SELECT substr(o.day,1,7) m, o.cur, SUM(CASE WHEN o.kind IN ('lend','i_repaid') THEN o.amount ELSE 0 END) g, "
                      "SUM(CASE WHEN o.kind IN ('borrow','repaid') THEN o.amount ELSE 0 END) t FROM ops o "
                      "JOIN people p ON p.id=o.person_id WHERE o.user_id=? AND o.deleted IS NULL AND p.deleted IS NULL "
                      "GROUP BY m, o.cur", uid)
        t = today()
        keys = [f"{(t.year * 12 + t.month - 1 - i) // 12}-{(t.year * 12 + t.month - 1 - i) % 12 + 1:02d}" for i in range(n)][::-1]
        out = {k: {"m": k, "out": {}, "in": {}} for k in keys}
        for r in rows:
            if r["m"] in out:
                out[r["m"]]["out"][r["cur"]] = r["g"]
                out[r["m"]]["in"][r["cur"]] = r["t"]
        return list(out.values())

    def last_op(self, uid):
        return self.one("SELECT * FROM ops WHERE user_id=? AND deleted IS NULL ORDER BY id DESC LIMIT 1", uid)

    def ops_of(self, uid, pid, limit=10, offset=0):
        return self.q("SELECT * FROM ops WHERE user_id=? AND person_id=? AND deleted IS NULL "
                      "ORDER BY day DESC, id DESC LIMIT ? OFFSET ?", uid, pid, limit, offset)

    def count_ops(self, uid, pid):
        return self.one("SELECT COUNT(*) c FROM ops WHERE user_id=? AND person_id=? AND deleted IS NULL", uid, pid)["c"]

    def attach_photo(self, uid, oid, file_id):
        self.x("UPDATE ops SET photo=? WHERE id=? AND user_id=?", file_id, oid, uid)
        self.log(uid, "photo", oid)

    def photos(self, uid, pid):
        return self.q("SELECT * FROM ops WHERE user_id=? AND person_id=? AND deleted IS NULL AND photo IS NOT NULL "
                      "ORDER BY day DESC, id DESC LIMIT 10", uid, pid)

    # ---------- qoldiq
    def bal(self, uid, pid) -> dict:
        rows = self.q("SELECT cur, SUM(CASE WHEN kind IN ('lend','i_repaid') THEN amount ELSE -amount END) s "
                      "FROM ops WHERE user_id=? AND person_id=? AND deleted IS NULL GROUP BY cur", uid, pid)
        return {r["cur"]: r["s"] for r in rows if r["s"]}

    def all_bal(self, uid) -> dict:
        rows = self.q("SELECT o.person_id, o.cur, SUM(CASE WHEN o.kind IN ('lend','i_repaid') THEN o.amount "
                      "ELSE -o.amount END) s FROM ops o JOIN people p ON p.id=o.person_id "
                      "WHERE o.user_id=? AND o.deleted IS NULL AND p.deleted IS NULL GROUP BY o.person_id, o.cur", uid)
        out = {}
        for r in rows:
            if r["s"]:
                out.setdefault(r["person_id"], {})[r["cur"]] = r["s"]
        return out

    def _auto_due(self, uid, pid):
        """Qarz to'liq yopilsa muddat ham olib tashlanadi."""
        p = self.person(uid, pid)
        if p and p["due"] and not self.bal(uid, pid):
            self.x("UPDATE people SET due=NULL, due_stage=NULL WHERE id=?", pid)

    # ---------- kurs
    def rate(self, cur="USD"):
        r = self.one("SELECT day, rate FROM rates WHERE cur=? ORDER BY day DESC LIMIT 1", cur)
        return (r["rate"], r["day"]) if r else (None, None)

    def set_rate(self, day, cur, rate):
        self.x("INSERT OR REPLACE INTO rates(day,cur,rate) VALUES(?,?,?)", day, cur, rate)

    # ---------- ismni topish
    def match(self, uid, tokens):
        """tokens -> {"st": one|many|fuzzy|new|none, "p"/"ps", "new", "n" (ism so'zlari soni), "hint"}"""
        if not tokens:
            return {"st": "none", "n": 0, "hint": None}
        names = [(p, p["name"].lower()) for p in self.people(uid)]
        for k in (3, 2, 1):
            if len(tokens) < k:
                continue
            words = tokens[:k]
            last, hint = strip_suffix(words[-1])
            for variant, h in ((" ".join(words), None), (" ".join(words[:-1] + [last]), hint)):
                hits = [p for p, n in names if n == variant.lower()]
                if hits:
                    return {"st": "one" if len(hits) == 1 else "many", "p": hits[0], "ps": hits, "n": k, "hint": h}
        t0 = tokens[0]
        s0, h0 = strip_suffix(t0)
        for v, h in ((t0.lower(), None), (s0.lower(), h0)):
            hits = [p for p, n in names if n.split()[0] == v]
            if hits:
                return {"st": "one" if len(hits) == 1 else "many", "p": hits[0], "ps": hits, "n": 1, "hint": h}
        name, hint, n = name_guess(tokens)
        pool = {n_: p for p, n_ in names}
        firsts = {}
        for p, n_ in names:
            firsts.setdefault(n_.split()[0], p)
        close = difflib.get_close_matches(name.lower(), list(pool), n=3, cutoff=0.75)
        close += [f for f in difflib.get_close_matches(name.lower().split()[0], list(firsts), n=3, cutoff=0.8)]
        ps = []
        close = [c for c in close if c[:1] == name.lower()[:1]]     # yozuv xatosi odatda bosh harfda bo'lmaydi
        for c in close:
            p = pool.get(c) or firsts.get(c)
            if p and p not in ps:
                ps.append(p)
        lower = not tokens[0][:1].isupper()
        return {"st": "fuzzy" if ps else "new", "ps": ps, "new": name, "n": n, "hint": hint, "lower": lower}

    # ---------- umumiy holat
    def summary(self, uid):
        allb = self.all_bal(uid)
        haq, qarz, nh, nq = {}, {}, 0, 0
        for pid, b in allb.items():
            if any(v > 0 for v in b.values()):
                nh += 1
            if any(v < 0 for v in b.values()):
                nq += 1
            for c, v in b.items():
                (haq if v > 0 else qarz)[c] = (haq if v > 0 else qarz).get(c, 0) + abs(v)
        over = soon = 0
        for p in self.people(uid):
            if p["due"] and p["id"] in allb:
                d = days_left(p["due"])
                over += d < 0
                soon += 0 <= d <= 7
        return {"haq": haq, "qarz": qarz, "nh": nh, "nq": nq, "over": over, "soon": soon}

    def backup(self, path):
        dst = sqlite3.connect(path)
        with dst:
            self.db.backup(dst)
        dst.close()


# ---------- ko'p qatorli import rejasi
def plan_batch(st: Store, uid, text, base_person=None):
    """Har qatorni tahlil qiladi; ismsiz qator oldingi odamga tegishli. Bazaga hech narsa yozmaydi.
    Qaytaradi: (items, need_name). items: dict(line, ok, why, pid|new, kind, minor, cur, day, due, note, remain)."""
    items, cur_p, new_names, run = [], base_person, {}, {}
    need_name = False
    for i, line in enumerate(l for l in text.splitlines() if l.strip()):
        e = parse(line, today())
        it = {"i": i + 1, "line": line.strip(), "ok": False, "why": ""}
        items.append(it)
        m = st.match(uid, e.tokens)
        note_from = 0
        if m["st"] == "one":
            cur_p, note_from = ("p", m["p"]["id"], m["p"]["name"]), m["n"]
        elif m["st"] == "many":
            it["why"] = f"bir nechta «{e.tokens[0]}» bor — to'liq ismini yozing"
            continue
        elif m["st"] in ("fuzzy", "new") and (not m.get("lower") or cur_p is None):
            key = m["new"].lower()
            cur_p, note_from = ("new", new_names.setdefault(key, m["new"]), m["new"]), m["n"]
        if cur_p is None:
            need_name = True
            it["why"] = "ism yo'q"
        it["who"] = cur_p
        it["note"] = " ".join(e.tokens[note_from:]) or None
        if e.amount is None:
            it["why"] = "summa topilmadi"
            continue
        if e.unsure_amount:
            it["why"] = f"summa birligi noaniq ({e.amount} ming? ${e.amount}?)"
            continue
        it["cur"] = e.cur or "UZS"
        it["minor"] = to_minor(e.amount, it["cur"])
        it["day"], it["due"] = e.opdate or today(), e.due
        key = (cur_p[0], cur_p[1], it["cur"]) if cur_p else None
        if key and key not in run:
            run[key] = st.bal(uid, cur_p[1]).get(it["cur"], 0) if cur_p[0] == "p" else 0
        if e.action == "remain":
            it["remain"] = True
            if key:
                have = run[key]
                want = it["minor"] * (-1 if have < 0 else 1)
                it["have"], it["want"] = have, want
            it["ok"] = cur_p is not None
            continue
        kind = decide(e.action, e.sign, m.get("hint"), run.get(key, 0))
        if not kind:
            it["why"] = "kim kimga bergani noaniq (berdim / oldim / qaytardi ...)"
            continue
        it["kind"] = kind
        if key:
            run[key] += SIGN[kind] * it["minor"]
        it["ok"] = cur_p is not None
    return items, need_name


def commit_batch(st: Store, uid, items, grp):
    """plan_batch natijasidagi to'g'ri (ok) qatorlarni yozadi. Qaytaradi: yozilgan yozuvlar soni."""
    made, n = {}, 0
    for it in items:
        if not it["ok"]:
            continue
        who, fresh = it["who"], 0
        if who[0] == "new":
            k = who[1].lower()
            if k not in made:
                made[k], fresh = st.add_person(uid, who[1]), 1
            pid = made[k]
        else:
            pid = who[1]
        if it.get("remain"):
            if it.get("due"):
                st.set_due(uid, pid, it["due"])
            continue
        st.add_op(uid, pid, it["kind"], it["minor"], it["cur"], it["day"], it.get("due"), it.get("note"),
                  src=it["line"], grp=grp, new_person=fresh)
        n += 1
    return n, made
