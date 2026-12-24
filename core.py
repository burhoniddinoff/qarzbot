"""Baza va hisob-kitob. Summalar butun son: so'm -> so'm, dollar -> sent.

Qoldiq (bir odam, bir valyuta) = berdim - qaytardi - oldim + qaytardim
  > 0 -> u sizga qarz (haqingiz),  < 0 -> siz unga qarzsiz.
Har jadvalda user_id bor: keyin boshqalar ham o'z daftarini yuritadi.
"""
import calendar
import difflib
import json
import sqlite3
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal

from parse import add_months, name_guess, parse, strip_suffix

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
CREATE TABLE IF NOT EXISTS plans(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, person_id INTEGER NOT NULL,
  cur TEXT NOT NULL, dir INTEGER NOT NULL, total INTEGER NOT NULL, per INTEGER, op_id INTEGER, after_op INTEGER NOT NULL,
  prev_due TEXT, created TEXT, deleted TEXT);
CREATE TABLE IF NOT EXISTS plan_items(id INTEGER PRIMARY KEY, plan_id INTEGER NOT NULL, day TEXT NOT NULL,
  amount INTEGER NOT NULL, stage TEXT);
CREATE TABLE IF NOT EXISTS cash(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, cur TEXT NOT NULL, kind TEXT NOT NULL,
  amount INTEGER NOT NULL, note TEXT, day TEXT NOT NULL, after_op INTEGER NOT NULL, created TEXT, deleted TEXT);
CREATE INDEX IF NOT EXISTS cash_u ON cash(user_id, cur);
CREATE INDEX IF NOT EXISTS plans_up ON plans(user_id, person_id);
CREATE INDEX IF NOT EXISTS plan_items_p ON plan_items(plan_id);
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


# ---------- bo'lib to'lash: sanalar va summalar
MAX_N = 60


def _on_day(d: date, dom: int) -> date:
    return d.replace(day=min(dom, calendar.monthrange(d.year, d.month)[1]))


def split_amount(total: int, n: int, cur: str, per=None):
    """Jami summani n ta to'lovga bo'ladi: hammasi teng va yaxlit (butun dollar / ming so'm), farqi oxirgisida."""
    if per and per < total:
        if per * (n - 1) >= total:
            n = -(-total // per)
        return [per] * (n - 1) + [total - per * (n - 1)]
    for step in ((100 if cur == "USD" else 1000), 1):
        lo = total // (n * step) * step
        opts = [(abs(total - e * n), -e) for e in (lo, lo + step) if 0 < e * (n - 1) < total]     # oxirgisi eng yaqini
        if opts and min(opts)[0] * 2 <= -min(opts)[1]:
            each = -min(opts)[1]
            return [each] * (n - 1) + [total - each * (n - 1)]
    base, extra = divmod(total, n)
    return [base + (i < extra) for i in range(n)]


def per_minor(spec, cur):
    """Shartdagi har safargi summa — qarz valyutasida (boshqa valyutada yozilgan bo'lsa hisobga olinmaydi)."""
    per = spec.get("per")
    if not per or (spec.get("per_cur") and spec["per_cur"] != cur):
        return None
    if spec.get("per_unsure") and cur == "UZS":
        per = per * 1000                         # "oyiga 500 dan" — 500 ming
    return to_minor(Decimal(per), cur)


def build_plan(total: int, cur: str, spec: dict, opday: date):
    """Shart (parse.find_plan) -> [(sana, summa), ...]; ma'lumot yetmasa None.
    Sanalar: birinchisi berilsa undan, oxirgisi berilsa orqaga sanab, oyning kuni berilsa eng yaqin shu kundan,
    bo'lmasa qarz sanasidan bir oy (hafta) keyin."""
    week = spec.get("unit") == "hafta"
    first, last, dom, n = spec.get("first"), spec.get("last"), spec.get("day"), spec.get("n")
    per = per_minor(spec, cur)
    if per and per >= total:
        per = None

    def step(d, i, day=None):
        return d + timedelta(weeks=i) if week else _on_day(add_months(d.replace(day=1), i), day or d.day)
    if not n and per:
        n = -(-total // per)
    if not n and last:
        n = 1
        while n < MAX_N and step(last, -n) > opday:
            n += 1
    if not n or not 2 <= n <= MAX_N or total < n:
        return None
    amounts = split_amount(total, n, cur, per)
    n = len(amounts)
    if last and not first:
        first, dom = (step(last, -(n - 1)), last.day) if step(last, -(n - 1)) > opday else (last, last.day)
    elif first:
        dom = first.day
    elif dom and not week:
        first = _on_day(opday, dom)
        if (first - opday).days < 10:            # bugun-erta berilgan pulning birinchi to'lovi — kelasi oy
            first = step(opday, 1, dom)
        if (first - opday).days < 10:
            first = step(first, 1, dom)
    else:
        first, dom = step(opday, 1), opday.day
    return [(step(first, i, dom), a) for i, a in enumerate(amounts)]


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


def plan_sign(e):
    """Bo'lib to'lash yozilgan bo'lsa bu yangi qarz (eski qarzni qaytarish emas) — belgi shuni bildiradi."""
    if e.plan and not e.sign:
        return {"i_gave": "+", "they_took": "+", "i_took": "-", "they_gave": "-"}.get(e.action)
    return e.sign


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
        if "plan_due" not in [r["name"] for r in self.q("PRAGMA table_info(people)")]:
            self.x("ALTER TABLE people ADD COLUMN plan_due INTEGER DEFAULT 0")   # 1 = muddatni jadval qo'ygan
        if "nocash" not in [r["name"] for r in self.q("PRAGMA table_info(ops)")]:
            self.x("ALTER TABLE ops ADD COLUMN nocash INTEGER DEFAULT 0")        # 1 = o'zidagi pulga ta'sir qilmaydi
        if "rate" not in [r["name"] for r in self.q("PRAGMA table_info(users)")]:
            self.x("ALTER TABLE users ADD COLUMN rate REAL")                         # o'z kursi, bo'sh = Markaziy bank
            self.x("ALTER TABLE users ADD COLUMN main_cur TEXT")                     # qoldiq qaysi valyutada ko'rsatiladi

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
               new_person=0, nocash=0):
        oid = self.x("INSERT INTO ops(user_id,person_id,kind,amount,cur,day,due,note,photo,src,grp,new_person,nocash,created)"
                     " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", uid, pid, kind, minor, cur, (day or today()).isoformat(),
                     due.isoformat() if due else None, note, photo, src, grp, new_person, int(bool(nocash)),
                     now().isoformat(timespec="seconds"))
        self.log(uid, "op_add", oid, [pid, kind, minor, cur, src])
        if due and kind in ("lend", "borrow") and self.next_pay(uid, pid):
            self.add_plan(uid, pid, cur, SIGN[kind], [(due, minor)], op_id=oid)   # jadval bor — muddat ham unga qo'shiladi
        elif due:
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
        pl = None if redo else self.one("SELECT prev_due FROM plans WHERE op_id=? AND deleted IS NULL ORDER BY id LIMIT 1", oid)
        self._auto_due(uid, o["person_id"], prev=pl and pl["prev_due"])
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
        if {"amount", "cur", "kind"} & set(f):
            self._resplit(uid, oid)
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

    def _auto_due(self, uid, pid, prev=None):
        """Jadval bo'lsa muddat = keyingi to'lov sanasi; jadval tugasa yoki qarz yopilsa muddat olib tashlanadi.
        prev — bekor qilingan jadvaldan oldingi muddat (qaytarib qo'yiladi)."""
        p = self.person(uid, pid)
        if not p:
            return
        nx = self.next_pay(uid, pid)
        if nx:
            if p["due"] != nx["day"] or not p["plan_due"]:
                self.x("UPDATE people SET due=?, due_stage=NULL, plan_due=1 WHERE id=?", nx["day"], pid)
            return
        due = p["due"]
        if p["plan_due"]:
            due = prev
        if not self.bal(uid, pid):
            due = None
        if due != p["due"] or p["plan_due"]:
            self.x("UPDATE people SET due=?, due_stage=NULL, plan_due=0 WHERE id=?", due, pid)

    # ---------- bo'lib to'lash jadvali
    def add_plan(self, uid, pid, cur, sign, items, op_id=None, per=None):
        """items: [(sana, summa)]. sign: +1 u sizga to'laydi, -1 siz to'laysiz."""
        after = op_id or self.one("SELECT COALESCE(MAX(id),0) m FROM ops WHERE person_id=?", pid)["m"]
        p = self.person(uid, pid)
        plid = self.x("INSERT INTO plans(user_id,person_id,cur,dir,total,per,op_id,after_op,prev_due,created) "
                      "VALUES(?,?,?,?,?,?,?,?,?,?)", uid, pid, cur, sign, sum(a for _, a in items), per, op_id, after,
                      None if p["plan_due"] else p["due"], now().isoformat(timespec="seconds"))
        for d, a in items:
            self.x("INSERT INTO plan_items(plan_id,day,amount) VALUES(?,?,?)", plid, d.isoformat(), a)
        self.log(uid, "plan_add", plid, [pid, cur, sign, [(d.isoformat(), a) for d, a in items]])
        self._auto_due(uid, pid)
        return plid

    def make_plan(self, uid, pid, cur, spec, opday=None):
        """Hozirgi qoldiqni bo'lib to'lashga o'tkazadi (eski jadval o'rniga). -> to'lovlar yoki None."""
        v = self.bal(uid, pid).get(cur, 0)
        items = build_plan(abs(v), cur, spec, opday or today()) if v else None
        if not items:
            return None
        self.drop_plan(uid, pid, cur, keep_due=False)
        sign = 1 if v > 0 else -1
        ops = self.q("SELECT id, kind, amount FROM ops WHERE person_id=? AND cur=? AND deleted IS NULL", pid, cur)
        same = ops[0]["id"] if len(ops) == 1 and ops[0]["amount"] == abs(v) else None
        self.add_plan(uid, pid, cur, sign, items, op_id=same, per=per_minor(spec, cur))
        return items

    def drop_plan(self, uid, pid, cur=None, keep_due=True):
        """Jadvalni bekor qiladi; oxirgi to'lov sanasi bitta umumiy muddat bo'lib qoladi."""
        left = [i for i in self.schedule(uid, pid) if i["rest"] and (cur is None or i["cur"] == cur)]
        ids = [r["id"] for r in self._plans(uid, pid) if cur is None or r["cur"] == cur]
        for i in ids:
            self.x("UPDATE plans SET deleted=? WHERE id=?", now().isoformat(timespec="seconds"), i)
            self.log(uid, "plan_drop", i)
        if ids:
            self._auto_due(uid, pid)
            if keep_due and left and not self.next_pay(uid, pid):
                self.set_due(uid, pid, date.fromisoformat(left[-1]["day"]))
        return len(ids)

    def _plans(self, uid, pid):
        return self.q("SELECT p.* FROM plans p LEFT JOIN ops o ON o.id=p.op_id WHERE p.user_id=? AND p.person_id=? "
                      "AND p.deleted IS NULL AND (p.op_id IS NULL OR o.deleted IS NULL) ORDER BY p.after_op, p.id", uid, pid)

    def _resplit(self, uid, oid):
        """Jadvalli qarz yozuvi tahrirlansa — to'lovlar yangi summaga qayta bo'linadi, sanalar o'zgarmaydi."""
        o = self.op(uid, oid)
        for pl in self.q("SELECT * FROM plans WHERE op_id=? AND deleted IS NULL", oid):
            its = self.q("SELECT * FROM plan_items WHERE plan_id=? ORDER BY day, id", pl["id"])
            if o["kind"] not in ("lend", "borrow") or o["amount"] < len(its):
                self.x("UPDATE plans SET deleted=? WHERE id=?", now().isoformat(timespec="seconds"), pl["id"])
                continue
            per = pl["per"] if o["cur"] == pl["cur"] else None
            parts = split_amount(o["amount"], len(its), o["cur"], per)
            while len(parts) < len(its):
                parts = split_amount(o["amount"], len(its), o["cur"])
            for it, a in zip(its, parts):
                self.x("UPDATE plan_items SET amount=? WHERE id=?", a, it["id"])
            self.x("UPDATE plans SET cur=?, dir=?, total=?, per=? WHERE id=?", o["cur"], SIGN[o["kind"]], o["amount"], per, pl["id"])

    def schedule(self, uid, pid):
        """To'lovlar holati: [{id, plan_id, day, amount, paid, rest, cur, dir, stage}], sana bo'yicha.
        To'langani saqlanmaydi, yozuvlardan hisoblanadi: jadvaldan keyingi har qaytarish eng yaqin sanadan yopib boradi,
        jadval qoldig'i esa umumiy qoldiqdan oshmaydi. Shu sabab bekor qilish/tahrirlashda o'zi to'g'rilanadi."""
        plans = self._plans(uid, pid)
        if not plans:
            return []
        out = []
        ops = self.q("SELECT id, kind, amount, cur FROM ops WHERE user_id=? AND person_id=? AND deleted IS NULL ORDER BY id", uid, pid)
        for cur in {p["cur"] for p in plans}:
            ev = [(o["id"], 0, o) for o in ops if o["cur"] == cur] + [(p["after_op"], 1, p) for p in plans if p["cur"] == cur]
            items, bal = [], 0

            def pay(sign, amount):
                for it in sorted((i for i in items if i["dir"] == sign), key=lambda i: (i["day"], i["id"])):
                    a = min(amount, it["amount"] - it["paid"])
                    it["paid"] += a
                    amount -= a
            for _, is_plan, e in sorted(ev, key=lambda x: (x[0], x[1], x[2]["id"])):
                if is_plan:
                    items += [dict(id=r["id"], plan_id=e["id"], day=r["day"], amount=r["amount"], paid=0, cur=cur,
                                   dir=e["dir"], stage=r["stage"]) for r in
                              self.q("SELECT * FROM plan_items WHERE plan_id=?", e["id"])]
                else:
                    bal += SIGN[e["kind"]] * e["amount"]
                    pay(-SIGN[e["kind"]], e["amount"])
                for sign in (1, -1):
                    over = sum(i["amount"] - i["paid"] for i in items if i["dir"] == sign) - max(0, sign * bal)
                    if over > 0:
                        pay(sign, over)
            out += items
        for it in out:
            it["rest"] = it["amount"] - it["paid"]
        return sorted(out, key=lambda i: (i["day"], i["id"]))

    def next_pay(self, uid, pid):
        return next((i for i in self.schedule(uid, pid) if i["rest"]), None)

    def item(self, uid, iid):
        """To'lov qatori va uning odami (faqat shu foydalanuvchiniki)."""
        return self.one("SELECT i.*, p.person_id, p.cur, p.dir FROM plan_items i JOIN plans p ON p.id=i.plan_id "
                        "WHERE i.id=? AND p.user_id=?", iid, uid)

    def move_item(self, uid, iid, day, following=False):
        """To'lov sanasini suradi; following — keyingi to'lanmaganlari ham suriladi, oylik bo'lsa har oy bir xil kunda qoladi."""
        it = self.item(uid, iid)
        old = date.fromisoformat(it["day"])
        todo = [(iid, day)]
        if following:
            def gap(a, b):
                return (b.year - a.year) * 12 + b.month - a.month
            months = gap(old, day) if day.day == old.day else 0
            was, new = old, day                                          # tayanch: eski va yangi sanasi
            for i in self.schedule(uid, it["person_id"]):
                if i["rest"] and i["id"] != iid and i["day"] >= it["day"] and (i["cur"], i["dir"]) == (it["cur"], it["dir"]):
                    d = date.fromisoformat(i["day"])
                    if d > was and add_months(was, gap(was, d)) == d:
                        todo.append((i["id"], add_months(new, gap(was, d))))
                    else:
                        was, new = d, add_months(d, months) if months else d + (day - old)
                        todo.append((i["id"], new))
        for i, d in todo:
            self.x("UPDATE plan_items SET day=?, stage=NULL WHERE id=?", d.isoformat(), i)
        self.log(uid, "plan_move", iid, [it["day"], day, following])
        self._auto_due(uid, it["person_id"])

    def expected(self, uid, a: date, b: date):
        """[a, b] oralig'ida kutilayotgan to'lovlar (jadval qatorlari va oddiy muddatlar):
        [{day, pid, name, cur, amount(+ sizga / - sizdan)}]"""
        out, allb = [], self.all_bal(uid)
        lo, hi = a.isoformat(), b.isoformat()
        for p in self.people(uid):
            sched = [i for i in self.schedule(uid, p["id"]) if i["rest"]]
            rows = [(i["day"], i["cur"], i["dir"] * i["rest"]) for i in sched]
            if not sched and p["due"]:
                rows = [(p["due"], c, v) for c, v in allb.get(p["id"], {}).items()]
            out += [dict(day=d, pid=p["id"], name=p["name"], cur=c, amount=v) for d, c, v in rows if lo <= d <= hi]
        return sorted(out, key=lambda r: (r["day"], r["name"].lower()))

    # ---------- o'zidagi pul
    def cash_add(self, uid, kind, cur, minor, note=None):
        """kind: set — hozir shuncha bor; in / out — kirim, chiqim; off — bu valyutada yuritilmasin."""
        if kind in ("in", "out") and cur not in self.cash(uid):
            self.cash_add(uid, "set", cur, 0, "auto")
        after = self.one("SELECT COALESCE(MAX(id),0) m FROM ops WHERE user_id=?", uid)["m"]
        cid = self.x("INSERT INTO cash(user_id,cur,kind,amount,note,day,after_op,created) VALUES(?,?,?,?,?,?,?,?)", uid, cur, kind,
                     minor, note, today().isoformat(), after, now().isoformat(timespec="seconds"))
        self.log(uid, "cash_" + kind, cid, [cur, minor, note])
        return cid

    def cash_undo(self, uid, cid):
        """Oxirgi pul yozuvini bekor qiladi (oldingi holat o'zi qaytadi)."""
        r = self.one("SELECT * FROM cash WHERE id=? AND user_id=? AND deleted IS NULL", cid, uid)
        if r:
            self.x("UPDATE cash SET deleted=? WHERE id=? OR (id=? AND note='auto' AND user_id=?)",
                   now().isoformat(timespec="seconds"), cid, cid - 1, uid)
            self.log(uid, "cash_undo", cid)
        return r

    def cash(self, uid):
        """{valyuta: {amount, day, moves}} — faqat summasi kiritilgan valyutalar.
        Oxirgi kiritilgan summa + undan keyingi kirim/chiqim va qarz yozuvlari: berilgan pul kamaytiradi, olingani ko'paytiradi.
        Eski sanali va «ta'sir qilmasin» deyilgan yozuvlar hisobga kirmaydi. Bekor qilish/tahrirlashda o'zi to'g'rilanadi."""
        out = {}
        for cur in CURS:
            s = self.one("SELECT * FROM cash WHERE user_id=? AND cur=? AND kind IN ('set','off') AND deleted IS NULL "
                         "ORDER BY id DESC LIMIT 1", uid, cur)
            if not s or s["kind"] == "off":
                continue
            moves = [(r["created"], r["amount"] if r["kind"] == "in" else -r["amount"], r["note"] or ("kirim" if r["kind"] == "in" else "chiqim"), None)
                     for r in self.q("SELECT * FROM cash WHERE user_id=? AND cur=? AND kind IN ('in','out') AND deleted IS NULL AND id>?",
                                     uid, cur, s["id"])]
            moves += [(o["created"], -SIGN[o["kind"]] * o["amount"], o["name"], o["id"]) for o in
                      self.q("SELECT o.*, p.name FROM ops o JOIN people p ON p.id=o.person_id WHERE o.user_id=? AND o.cur=? AND o.id>? "
                             "AND o.day>=? AND o.nocash=0 AND o.deleted IS NULL AND p.deleted IS NULL", uid, cur, s["after_op"], s["day"])]
            moves.sort(key=lambda m: m[0])
            out[cur] = {"amount": s["amount"] + sum(m[1] for m in moves), "day": s["day"], "moves": moves, "after": s["after_op"]}
        return out

    def set_nocash(self, uid, oids, flag=1):
        """Yozuv o'zidagi pulga ta'sir qilsin/qilmasin (masalan nasiyaga mol berilgan yoki eski qarz kiritilgan)."""
        for oid in oids:
            self.x("UPDATE ops SET nocash=? WHERE id=? AND user_id=?", int(flag), oid, uid)
        self.log(uid, "nocash", None, [list(oids), int(flag)])

    def main_cur(self, uid):
        return (self.user(uid) or {"main_cur": None})["main_cur"] or "UZS"

    def conv(self, uid, d, cur):
        """{valyuta: summa} -> hammasi bitta valyutada, foydalanuvchi kursida (kurs bo'lmasa None)."""
        r = self.rate_of(uid)[0]
        if not r:
            return None
        if cur == "UZS":
            return d.get("UZS", 0) + round(d.get("USD", 0) / 100 * r)
        v = d.get("USD", 0) + d.get("UZS", 0) / r * 100
        return round(v / 100) * 100 if d.get("UZS") and abs(v) >= 1000 else round(v)      # o'girilgan summada sent ortiqcha

    def in_total(self, uid, d, sign=True, eq=False):
        """{valyuta: summa} -> bitta matn. Bitta valyuta bo'lsa o'zi, ikkita bo'lsa asosiy valyutada. eq — yonida ikkinchisi ham."""
        used, m = [c for c in CURS if d.get(c)], self.main_cur(uid)
        if (len(used) == 2 or (eq and used)) and self.rate_of(uid)[0]:
            o = "USD" if m == "UZS" else "UZS"
            return fmt(self.conv(uid, d, m), m, sign=sign) + (f" (≈ {fmt(self.conv(uid, d, o), o, sign=sign)})" if eq else "")
        return " ".join(fmt(d[c], c, sign=sign) for c in used) or "0"

    # ---------- kurs
    def rate_of(self, uid):
        """Shu odam uchun 1$ necha so'm: (kurs, MB sanasi, o'zi kiritganmi)."""
        u = self.user(uid)
        return (u["rate"], None, True) if u and u["rate"] else (*self.rate("USD"), False)

    def rate_ok(self, v):
        mb = self.rate("USD")[0]
        return mb / 2 <= v <= mb * 2 if mb else 1000 <= v <= 100000

    def rate_near(self, v):
        """Nol tushib qolgan yoki ortiqcha yozilgan kursning to'g'risi: 1200 -> 12000, 120000 -> 12000."""
        return next((x for x in (v * 10, v / 10) if self.rate_ok(x)), None)

    def set_own_rate(self, uid, v):
        """v=None — Markaziy bank kursiga qaytish. False — bunday kurs bo'lmaydi (adashib yozilgan)."""
        if v is not None and not self.rate_ok(v):
            return False
        self.x("UPDATE users SET rate=? WHERE id=?", v, uid)
        self.log(uid, "rate", None, [v])
        return True

    def set_main_cur(self, uid, cur):
        self.x("UPDATE users SET main_cur=? WHERE id=?", cur, uid)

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
        cash = {c: v["amount"] for c, v in self.cash(uid).items()}
        net = {c: haq.get(c, 0) - qarz.get(c, 0) for c in CURS}
        return {"haq": haq, "qarz": qarz, "nh": nh, "nq": nq, "over": over, "soon": soon, "cash": cash, "net": net,
                "both": all(haq.get(c) or qarz.get(c) or cash.get(c) for c in CURS),       # ikki valyuta aralash — kurs kerak
                "total": {c: net[c] + cash.get(c, 0) for c in CURS}}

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
        kind = decide(e.action, plan_sign(e), m.get("hint"), run.get(key, 0))
        if not kind:
            it["why"] = "kim kimga bergani noaniq (berdim / oldim / qaytardi ...)"
            continue
        it["kind"] = kind
        if e.plan and kind in ("lend", "borrow"):
            it["plan"] = build_plan(it["minor"], it["cur"], e.plan, it["day"])
            it["per"] = per_minor(e.plan, it["cur"])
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
        oid = st.add_op(uid, pid, it["kind"], it["minor"], it["cur"], it["day"], it.get("due"), it.get("note"),
                        src=it["line"], grp=grp, new_person=fresh)
        if it.get("plan"):
            st.add_plan(uid, pid, it["cur"], SIGN[it["kind"]], it["plan"], op_id=oid, per=it.get("per"))
        n += 1
    return n, made
