"""Qarz daftar boti (aiogram 3). Ishga tushirish: python bot.py  (config.json shu papkada yoki QARZ_CFG).

Yozish erkin matn bilan (parse.py), baza core.py. Ish vaqtida LLM yo'q.
"""
import asyncio
import html
import json
import logging
import os
import secrets
import socket
import time
from datetime import date, datetime, timedelta

import aiohttp
from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandStart
from aiogram.types import (BotCommand, CallbackQuery, FSInputFile, InlineKeyboardButton, InlineKeyboardMarkup,
                           InputMediaPhoto, KeyboardButton, MenuButtonWebApp, Message, ReplyKeyboardMarkup,
                           WebAppInfo)

from core import (CURS, Store, bal_lines, bal_short, commit_batch, days_left, days_word, decide, dfmt,
                  due_stage, fmt, kind_text, now, plan_batch, to_minor, today)
from parse import add_months, name_guess, parse, parse_due_only

HERE = os.path.dirname(os.path.abspath(__file__))
CFG = json.load(open(os.environ.get("QARZ_CFG", os.path.join(HERE, "config.json")), encoding="utf-8-sig"))
OWNER = int(CFG["owner_id"])
DB = CFG.get("db") or os.path.join(HERE, "qarz.db")
BK = os.path.join(os.path.dirname(os.path.abspath(DB)), "backups")
st = Store(DB)
if not st.user(OWNER):
    st.upsert_user(OWNER, "Egasi", None, allowed=1, admin=1)
log = logging.getLogger("qarz")
rt = Router()
def E(v):
    return html.escape(str(v), quote=False)


PEND = {}       # token -> {"uid", "ts", ...}  (qoralama yoki import; xotirada)
AWAIT = {}      # uid -> (holat, qiymat): due / name / dname / bname

SHORT = {"lend": "⬆️ berdingiz", "borrow": "⬇️ oldingiz", "repaid": "↩️ qaytardi", "i_repaid": "↪️ qaytardingiz"}
MENU = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="📊 Holat"), KeyboardButton(text="📒 Odamlar")],
                                     [KeyboardButton(text="⏰ Muddatlar"), KeyboardButton(text="❓ Yordam")]],
                           resize_keyboard=True, input_field_placeholder="Masalan: Ali 500k berdim")
HELP = """<b>Qanday yoziladi</b> — oddiy gap bilan:
<code>Ali 500k berdim</code> — Ali sizga qarz
<code>Validan 200$ oldim</code> — siz Valiga qarz
<code>Ali 300 ming qaytardi</code>
<code>Dilshodga 1 mln qaytardim</code>
<code>Ali 500k berdim 20.12 gacha</code> — muddat bilan
<code>+Sardor 50$ telefon uchun</code> — «+» menga qarz, «-» men oldim
<code>Ali 1000$ qoldi</code> — qoldiqni tekshirish yoki tuzatish
<code>Ali</code> — Ali kartasi

<b>Summa:</b> 500k, 500 ming, 1,5 mln, 2 500 000, $200, 200 dollar
<b>Muddat:</b> 20.12 gacha, ertaga, 1 haftaga, 2 oyga, yanvar oxiri
<b>Eski sana:</b> qator boshida — <code>01.11 Ali 500k berdim</code>
<b>Ko'p qator</b> bitta xabarda — hammasi birdan kiritiladi (ismsiz qatorlar oldingi odamniki).
<b>Rasm</b> (chek, tilxat) yuborsangiz — oxirgi yozuvga biriktiriladi.

Har yozuvdan keyin <b>↩️ Bekor qilish</b> tugmasi bor. /bekor — oxirgi yozuvni bekor qilish."""


WEBAPP = CFG.get("webapp_url")


def kb(*rows):
    """Qatorlar: (matn, callback) juftlari yoki tayyor InlineKeyboardButton."""
    rows = [r for r in rows if r]
    return InlineKeyboardMarkup(inline_keyboard=[[b if isinstance(b, InlineKeyboardButton)
                                                  else InlineKeyboardButton(text=b[0], callback_data=b[1]) for b in r]
                                                 for r in rows]) if rows else None


def app_row(path=""):
    """Mini App tugmasi (sozlamada webapp_url bo'lsa)."""
    return [InlineKeyboardButton(text="📱 Daftarni ochish", web_app=WebAppInfo(url=WEBAPP + path))] if WEBAPP else None


def allowed(u) -> bool:
    r = st.user(u.id) if u else None
    return bool(r and r["allowed"])


def token(data):
    for k in [k for k, v in PEND.items() if time.time() - v["ts"] > 86400]:
        PEND.pop(k, None)
    t = secrets.token_hex(4)
    PEND[t] = dict(data, ts=time.time())
    return t


def recent(uid, n):
    return st.q("SELECT p.* FROM people p LEFT JOIN ops o ON o.person_id=p.id AND o.deleted IS NULL "
                "WHERE p.user_id=? AND p.deleted IS NULL GROUP BY p.id ORDER BY COALESCE(MAX(o.id),0) DESC, p.id DESC "
                "LIMIT ?", uid, n)


async def edit(c: CallbackQuery, text, markup=None):
    try:
        await c.message.edit_text(text, reply_markup=markup)
    except TelegramBadRequest as e:
        if "not modified" not in str(e):
            await c.message.answer(text, reply_markup=markup)


# ======================= ko'rinishlar
def op_view(uid, oid, before=None, head="✅ <b>Yozildi</b>"):
    o = st.op(uid, oid)
    p = st.person(uid, o["person_id"])
    name, b = E(p["name"]), st.bal(uid, p["id"])
    lines = [head + (f" · {dfmt(o['day'])}" if o["day"] != today().isoformat() else ""),
             f"👤 <b>{name}</b>" + (" 🆕" if o["new_person"] else ""),
             f"{kind_text(o['kind'], name)}: <b>{fmt(o['amount'], o['cur'])}</b>"]
    if p["due"]:
        lines.append(f"📅 Muddat: {dfmt(p['due'])} ({days_word(p['due'])})")
    if o["note"]:
        lines.append(f"📝 {E(o['note'])}")
    if o["photo"]:
        lines.append("📎 Rasm biriktirilgan")
    if before is not None:
        after = b.get(o["cur"], 0)
        if before and not after:
            lines.append("🎉 Hisob yopildi!")
        elif before * after < 0:
            lines.append("⚠️ Qoldiq teskari tomonga o'tdi — tekshirib ko'ring")
    lines += ["━━━━━━━━━━"] + bal_lines(name, b)
    return "\n".join(lines), kb([("↩️ Bekor qilish", f"u:{oid}"), ("📅 Muddat", f"d:{p['id']}")],
                                [(f"👤 {p['name'][:28]}", f"c:{p['id']}")])


def op_line(o):
    s = f"{o['day'][8:10]}.{o['day'][5:7]}.{o['day'][2:4]} {SHORT[o['kind']]} {fmt(o['amount'], o['cur'])}"
    if o["note"]:
        s += f" · {E(o['note'][:40])}"
    return s + (" 📎" if o["photo"] else "")


def card_view(uid, pid):
    p = st.person(uid, pid)
    if not p or p["deleted"]:
        return "Bu odam o'chirilgan.", None
    b = st.bal(uid, pid)
    lines = [f"👤 <b>{E(p['name'])}</b>"] + bal_lines(E(p["name"]), b)
    lines.append(f"📅 Muddat: {dfmt(p['due'])} ({days_word(p['due'])})" if p["due"] else "📅 Muddat yo'q")
    ops = st.ops_of(uid, pid, 8)
    if ops:
        lines += ["", "<b>Oxirgi yozuvlar:</b>"] + [op_line(o) for o in ops]
        n = st.count_ops(uid, pid)
        if n > len(ops):
            lines.append(f"… jami {n} ta yozuv")
    nph = len(st.photos(uid, pid))
    return "\n".join(lines), kb(
        [("✅ Hisobni yopish", f"s:{pid}"), ("📅 Muddat", f"d:{pid}")] if b else [("📅 Muddat", f"d:{pid}")],
        [("📜 Tarix", f"h:{pid}:0")] + ([(f"📎 Cheklar ({nph})", f"f:{pid}")] if nph else []),
        [("✏️ Ismi", f"n:{pid}"), ("🗑 O'chirish", f"x:{pid}")])


def rate_usd():
    r, day = st.rate("USD")
    return r, day


def list_view(uid, page=0, closed=False):
    allb = st.all_bal(uid)
    ppl = st.people(uid)
    r, _ = rate_usd()
    r = r or 12000
    if closed:
        rows = [p for p in ppl if p["id"] not in allb]
        title = f"🗂 <b>Yopilgan hisoblar</b> — {len(rows)} ta"
    else:
        rows = [p for p in ppl if p["id"] in allb]

        def key(p):
            d = days_left(p["due"]) if p["due"] else 9999
            b = allb[p["id"]]
            return (0 if d < 0 else 1, d, -abs(b.get("UZS", 0) + b.get("USD", 0) / 100 * r))
        rows.sort(key=key)
        title = f"📒 <b>Odamlar</b> — {len(rows)} ta ochiq hisob\n🟢 sizga qarz · 🔴 siz qarzsiz · ⚠️ muddati o'tgan"
    if not ppl:
        return "📒 Hali hech kim yo'q.\nMasalan yozing: <code>Ali 500k berdim</code>", None
    btn = []
    for p in rows[page * 10:page * 10 + 10]:
        b = allb.get(p["id"], {})
        if closed:
            mark = "⚪"
        elif p["due"] and days_left(p["due"]) < 0:
            mark = "⚠️"
        else:
            vals = list(b.values())
            mark = "🟢" if all(v > 0 for v in vals) else "🔴" if all(v < 0 for v in vals) else "🟡"
        btn.append([(f"{mark} {p['name'][:24]}" + (f" · {bal_short(b)}" if b else ""), f"c:{p['id']}")])
    nav = []
    if page > 0:
        nav.append(("⬅️", f"pl:{page - 1}:{int(closed)}"))
    if (page + 1) * 10 < len(rows):
        nav.append(("➡️", f"pl:{page + 1}:{int(closed)}"))
    other = len(ppl) - len(allb) if not closed else len(allb)
    tail = [("📒 Ochiqlar", "pl:0:0")] if closed else ([(f"🗂 Yopilganlar ({other})", "pl:0:1")] if other else [])
    return title, kb(*btn, nav, tail)


def summary_view(uid):
    s = st.summary(uid)
    r, rday = rate_usd()
    lines = ["📊 <b>Umumiy holat</b>"]
    if s["haq"]:
        lines.append(f"\n🟢 <b>Sizga qarzdorlar</b> — {s['nh']} kishi")
        lines += [f"     {fmt(s['haq'][c], c)}" for c in CURS if s["haq"].get(c)]
    if s["qarz"]:
        lines.append(f"\n🔴 <b>Sizning qarzingiz</b> — {s['nq']} kishi")
        lines += [f"     {fmt(s['qarz'][c], c)}" for c in CURS if s["qarz"].get(c)]
    if not s["haq"] and not s["qarz"]:
        lines.append("\nHech kim qarz emas, siz ham hech kimga qarz emassiz. 👌")
        return "\n".join(lines), kb(app_row())
    net = {c: s["haq"].get(c, 0) - s["qarz"].get(c, 0) for c in CURS}
    used = [c for c in CURS if s["haq"].get(c) or s["qarz"].get(c)]
    lines.append("━━━━━━━━━━")
    if len(used) == 2 and r:
        tot = net["UZS"] + round(net["USD"] / 100 * r)
        lines.append(f"💰 Sof: <b>{fmt(tot, 'UZS', sign=True)}</b>\n     (1$ = {fmt(round(r), 'UZS')}, MB {dfmt(rday)})")
    else:
        lines += [f"💰 Sof: <b>{fmt(net[c], c, sign=True)}</b>" for c in used]
    if s["over"] or s["soon"]:
        lines.append(f"⏰ Muddati o'tgan: {s['over']} · 7 kun ichida: {s['soon']}")
    return "\n".join(lines), kb([("📒 Odamlar", "pl:0:0"), ("⏰ Muddatlar", "dl")], app_row())


def dues_view(uid):
    allb = st.all_bal(uid)
    ppl = sorted([p for p in st.people(uid) if p["due"] and p["id"] in allb], key=lambda p: p["due"])
    if not ppl:
        return "⏰ Muddat qo'yilgan ochiq qarz yo'q.", None
    lines = ["⏰ <b>Muddatlar</b>"]
    for p in ppl:
        n = days_left(p["due"])
        mark = "⚠️" if n < 0 else "🔔" if n <= 3 else "📅"
        lines.append(f"{mark} {dfmt(p['due'])} <b>{E(p['name'])}</b> — {bal_short(allb[p['id']])} ({days_word(p['due'])})")
    return "\n".join(lines), kb(*[[(f"👤 {p['name'][:30]}", f"c:{p['id']}")] for p in ppl[:10]])


def due_menu(uid, pid):
    p = st.person(uid, pid)
    t = today()
    opts = [("+3 kun", t + timedelta(days=3)), ("+1 hafta", t + timedelta(days=7)), ("+2 hafta", t + timedelta(days=14)),
            ("+1 oy", add_months(t, 1)), ("+3 oy", add_months(t, 3))]
    btn = [(f"{lbl} ({d.strftime('%d.%m')})", f"dd:{pid}:{d.isoformat()}") for lbl, d in opts]
    cur = f"hozir: {dfmt(p['due'])}" if p["due"] else "hozir yo'q"
    return (f"📅 <b>{E(p['name'])}</b> uchun muddat ({cur}):",
            kb(btn[:3], btn[3:], [("✍️ Sana yozaman", f"dw:{pid}"), ("❌ Muddatsiz", f"dn:{pid}")]))


# ======================= yozish (qoralama)
def new_draft(uid, text, photo=None):
    e = parse(text, today())
    mt = st.match(uid, e.tokens)
    d = dict(uid=uid, src=text.strip(), tokens=e.tokens, amount=e.amount, cur=e.cur, unsure=e.unsure_amount,
             action=e.action, sign=e.sign, due=e.due, day=e.opdate, photo=photo, pid=None, new=None, mode=None,
             cands=[], n=mt["n"], hint=mt.get("hint"), kind=None)
    if mt["st"] == "one":
        d["pid"] = mt["p"]["id"]
    elif mt["st"] == "many":
        d["mode"], d["cands"] = "many", [p["id"] for p in mt["ps"]]
    elif mt["st"] == "fuzzy":
        d["mode"], d["cands"], d["new"] = "fuzzy", [p["id"] for p in mt["ps"]], mt["new"]
    elif mt["st"] == "new":
        d["new"] = mt["new"]
        d["mode"] = "lower" if mt.get("lower") else None
    else:
        d["mode"] = "none"
    return d, e, mt


def advance(d, tok):
    """Qoralamani oxirigacha olib boradi: savol kerak bo'lsa (matn, tugmalar, None), yozilsa (matn, tugmalar, oid)."""
    uid = d["uid"]
    head = f"📝 «{E(d['src'][:80])}»\n"
    if d["mode"]:
        rows = []
        if d["mode"] in ("many", "fuzzy"):
            rows = [[(f"👤 {st.person(uid, pid)['name'][:30]}", f"p:{tok}:{pid}")] for pid in d["cands"][:6]]
            if d["mode"] == "fuzzy":
                rows.append([(f"🆕 Yangi odam: {d['new'][:24]}", f"p:{tok}:new")])
            q = "👤 Qaysi biri?" if d["mode"] == "many" else f"👤 «{E(d['new'])}» — shu odammi?"
        elif d["mode"] == "lower":
            rows = [[(f"🆕 Ha, «{d['new'][:20]}» — yangi odam", f"p:{tok}:new")]]
            rows += [[(f"👤 {p['name'][:30]}", f"p:{tok}:{p['id']}:0")] for p in recent(uid, 6)]
            q = f"👤 «{E(d['new'])}» — yangi odammi? Agar bu izoh bo'lsa, odamni tanlang:"
        else:
            rows = [[(f"👤 {p['name'][:30]}", f"p:{tok}:{p['id']}:0")] for p in recent(uid, 8)]
            rows.append([("✍️ Ism yozaman", f"p:{tok}:type")])
            q = "👤 Kim bilan? Tanlang yoki ismini yozing:"
        return head + q, kb(*rows), None
    if d["unsure"]:
        a = d["amount"]
        return (head + f"💵 «{a}» — qaysi summa?",
                kb([(fmt(to_minor(a * 1000, "UZS"), "UZS"), f"a:{tok}:k"), (fmt(to_minor(a, "USD"), "USD"), f"a:{tok}:usd")],
                   [(fmt(to_minor(a, "UZS"), "UZS"), f"a:{tok}:uzs")]), None)
    cur = d["cur"] or "UZS"
    minor = to_minor(d["amount"], cur)
    bal = st.bal(uid, d["pid"]).get(cur, 0) if d["pid"] else 0
    name = E(st.person(uid, d["pid"])["name"] if d["pid"] else d["new"])
    if d["action"] == "remain":
        return remain_step(d, tok, minor, cur, bal, name, head)
    kind = d["kind"] or decide(d["action"], d["sign"], d["hint"], bal)
    if not kind:
        return (head + f"🤔 <b>{name}</b> — {fmt(minor, cur)}. Kim kimga?",
                kb([("⬆️ Men berdim", f"k:{tok}:lend"), ("⬇️ Men oldim", f"k:{tok}:borrow")],
                   [("↩️ U qaytardi", f"k:{tok}:repaid"), ("↪️ Men qaytardim", f"k:{tok}:i_repaid")]), None)
    return save(d, kind, minor, cur, bal)


def remain_step(d, tok, minor, cur, bal, name, head):
    uid = d["uid"]
    if bal == 0 and not d.get("rdir"):
        return (head + f"📌 <b>{name}</b>: qoldiq {fmt(minor, cur)}. Kim kimga qarz?",
                kb([("🟢 U menga qarz", f"r:{tok}:plus"), ("🔴 Men unga qarzman", f"r:{tok}:minus")]), None)
    want = -minor if (d.get("rdir") == "minus" or (bal < 0 and d.get("rdir") != "plus")) else minor
    due_txt = ""
    if want == bal or d.get("rfix") == "keep":
        if d["due"] and d["pid"]:
            st.set_due(uid, d["pid"], d["due"])
            due_txt = f"\n📅 Muddat: {dfmt(d['due'])} ({days_word(d['due'])})"
        msg = "✅ Qoldiq hisob bilan bir xil." if want == bal else "👌 Hisob o'zgarmadi."
        return (f"{msg}\n👤 <b>{name}</b>{due_txt}\n━━━━━━━━━━\n" + "\n".join(bal_lines(name, st.bal(uid, d['pid']))),
                kb([(f"👤 {name[:28]}", f"c:{d['pid']}")]), 0)
    if bal and not d.get("rfix"):
        return (head + f"📌 <b>{name}</b>: hisobda <b>{fmt(abs(bal), cur)}</b>, siz <b>{fmt(minor, cur)}</b> dedingiz "
                f"(farq {fmt(abs(want - bal), cur)}).\nHisobni to'g'rilaymi?",
                kb([(f"✅ Ha, {fmt(minor, cur)} ga tenglash", f"r:{tok}:fix")], [("Yo'q, hisob to'g'ri", f"r:{tok}:keep")]),
                None)
    diff = want - bal
    note = "boshlang'ich qoldiq" if bal == 0 else f"tuzatish: qoldiq {fmt(minor, cur)} deb yozildi"
    return save(d, "lend" if diff > 0 else "borrow", abs(diff), cur, bal, note)


def save(d, kind, minor, cur, bal, note=None):
    uid, fresh = d["uid"], 0
    if not d["pid"]:
        d["pid"], fresh = st.add_person(uid, d["new"]), 1
    note = note or (" ".join(d["tokens"][d["n"]:]) or None)
    oid = st.add_op(uid, d["pid"], kind, minor, cur, d["day"], d["due"], note, d["photo"], d["src"], new_person=fresh)
    text, markup = op_view(uid, oid, before=bal)
    return text, markup, oid


async def handle_text(m: Message, text: str, photo=None):
    uid = m.from_user.id
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if len(lines) > 1:
        return await start_batch(m, uid, text)
    d, e, mt = new_draft(uid, text, photo)
    if e.amount is None:
        if mt["st"] == "one":
            t, k = card_view(uid, mt["p"]["id"])
            return await m.answer(t, reply_markup=k)
        if mt["st"] in ("many", "fuzzy") and mt["ps"]:
            return await m.answer("👤 Kimni ochay?", reply_markup=kb(*[[(f"👤 {p['name']}", f"c:{p['id']}")] for p in mt["ps"][:6]]))
        return await m.answer("🤔 Tushunmadim. Masalan: <code>Ali 500k berdim</code>\nBatafsil: /yordam")
    tok = token({"uid": uid, "d": d})
    t, k, oid = advance(d, tok)
    if oid is not None:
        PEND.pop(tok, None)
    await m.answer(t, reply_markup=k)


# ======================= import (ko'p qator)
def batch_preview(uid, tok, items):
    ok = [it for it in items if it["ok"] and not it.get("remain")]
    mism, bad = [], []
    lines = [f"📥 <b>Import: {len(items)} qator</b>"]
    if ok:
        lines.append(f"✅ <b>{len(ok)} ta yoziladi:</b>")
    seen = set()
    for it in items:
        who = it.get("who")
        wname = (E(who[2]) + (" 🆕" if who[0] == "new" and who[1].lower() not in seen else "")) if who else "?"
        if who:
            seen.add(who[1].lower() if who[0] == "new" else who[1])
        if it["ok"] and it.get("remain"):
            cur, have, want = it["cur"], it.get("have", 0), it.get("want", 0)
            if have == want:
                lines.append(f"✅ {it['i']}. {wname}: qoldiq {fmt(abs(want), cur)} — hisob bilan bir xil")
            else:
                lines.append(f"⚠️ {it['i']}. {wname}: siz qoldiq <b>{fmt(abs(want), cur)}</b> dedingiz, hisobda "
                             f"<b>{fmt(abs(have), cur)}</b> chiqyapti (farq {fmt(abs(want - have), cur)})")
                mism.append(it)
            if it.get("due"):
                lines.append(f"      📅 muddat {dfmt(it['due'])} qo'yiladi")
        elif it["ok"]:
            lines.append(f"{it['i']}. {it['day'].strftime('%d.%m.%y')} {wname} — {SHORT[it['kind']]} "
                         f"<b>{fmt(it['minor'], it['cur'])}</b>" + (f" · 📅 {dfmt(it['due'])}" if it.get("due") else "")
                         + (f" · {E(it['note'])}" if it.get("note") else ""))
        else:
            bad.append(f"❔ {it['i']}. «{E(it['line'][:60])}» — {it['why']}")
    if bad:
        lines += [f"\n<b>Tushunilmadi ({len(bad)})</b> — to'g'rilab alohida yuboring:"] + bad
    text = "\n".join(lines)
    if len(text) > 3900:
        text = text[:3850].rsplit("\n", 1)[0] + "\n…"
    PEND[tok]["mism"] = mism
    rows = []
    if ok or any(it.get("remain") and it["ok"] for it in items):
        rows.append([(f"✅ {len(ok)} tasini yozish", f"bc:{tok}")])
    if mism:
        rows.append([("✅ Yozish + qoldiqni tenglash", f"bf:{tok}")])
    rows.append([("❌ Bekor", f"bx:{tok}")])
    return text, kb(*rows)


async def start_batch(m: Message, uid, text, base=None, tok=None):
    items, need = plan_batch(st, uid, text, base)
    if tok:
        PEND[tok].update(items=items, base=base)
    else:
        tok = token({"uid": uid, "batch": text, "items": items, "base": base})
    if need and base is None:
        AWAIT[uid] = ("bname", tok)
        rows = [[(f"👤 {p['name'][:30]}", f"bp:{tok}:{p['id']}")] for p in recent(uid, 6)]
        return await m.answer(f"📥 {len(items)} qator. Ismsiz qatorlar kimga tegishli?\n"
                              f"Ismini yozing (masalan: <code>Sardor</code>) yoki tanlang:", reply_markup=kb(*rows))
    t, k = batch_preview(uid, tok, items)
    await m.answer(t, reply_markup=k)


def batch_commit(uid, tok, fix):
    pb = PEND.pop(tok, None)
    if not pb:
        return "Bu import eskirgan — matnni qayta yuboring.", None
    n, made = commit_batch(st, uid, pb["items"], tok)
    touched = set(made.values()) | {it["who"][1] for it in pb["items"] if it["ok"] and it["who"][0] == "p"}
    if fix:
        for it in pb.get("mism", []):
            pid = it["who"][1] if it["who"][0] == "p" else made[it["who"][1].lower()]
            diff = it["want"] - it["have"]
            st.add_op(uid, pid, "lend" if diff > 0 else "borrow", abs(diff), it["cur"],
                      note=f"tuzatish: qoldiq {fmt(abs(it['want']), it['cur'])} deb yozildi", src=it["line"], grp=tok)
            n += 1
    lines = [f"📥 <b>{n} ta yozuv kiritildi</b>"]
    for pid in touched:
        p = st.person(uid, pid)
        lines += ["", f"👤 <b>{E(p['name'])}</b>"] + bal_lines(E(p["name"]), st.bal(uid, pid))
        if p["due"]:
            lines.append(f"📅 Muddat: {dfmt(p['due'])} ({days_word(p['due'])})")
    return "\n".join(lines), kb([("↩️ Hammasini bekor qilish", f"ug:{tok}")])


# ======================= begona foydalanuvchi
@rt.message(lambda m: m.from_user is not None and not allowed(m.from_user))
async def stranger(m: Message):
    u = m.from_user
    r = st.user(u.id)
    st.upsert_user(u.id, u.full_name, u.username)
    if not r or not r["requested"]:
        st.x("UPDATE users SET requested=? WHERE id=?", now().isoformat(timespec="seconds"), u.id)
        tag = f" @{u.username}" if u.username else ""
        await m.bot.send_message(OWNER, f"🆕 <b>{E(u.full_name)}</b>{E(tag)} (id {u.id}) botdan foydalanmoqchi.",
                                 reply_markup=kb([("✅ Ruxsat berish", f"ua:{u.id}"), ("❌ Yo'q", f"un:{u.id}")]))
    await m.answer("👋 Bu bot hozircha yopiq. So'rovingiz egasiga yuborildi — ruxsat berilsa xabar keladi.")


# ======================= buyruqlar va menyu
@rt.message(CommandStart())
async def start(m: Message):
    st.upsert_user(m.from_user.id, m.from_user.full_name, m.from_user.username)
    await m.answer(f"👋 Assalomu alaykum, {E(m.from_user.first_name)}!\nBu — qarz daftaringiz. "
                   "Kim sizga, siz kimga qarz — oddiy gap bilan yozing, men hisoblab, muddatini eslatib turaman.\n\n"
                   + HELP, reply_markup=MENU)
    if m.from_user.id == OWNER:          # /start dan oldin yuborilmay qolgan zaxira
        try:
            await run_backup(m.bot)
        except Exception:
            log.exception("start backup")


@rt.message(Command("yordam"))
@rt.message(F.text == "❓ Yordam")
async def help_(m: Message):
    await m.answer(HELP, reply_markup=MENU)


@rt.message(Command("holat"))
@rt.message(F.text == "📊 Holat")
async def holat(m: Message):
    if not st.rate()[0] or st.rate()[1] != today().isoformat():
        await refresh_rate()
    t, k = summary_view(m.from_user.id)
    await m.answer(t, reply_markup=k)


@rt.message(Command("odamlar"))
@rt.message(F.text == "📒 Odamlar")
async def odamlar(m: Message):
    t, k = list_view(m.from_user.id)
    await m.answer(t, reply_markup=k)


@rt.message(Command("muddatlar"))
@rt.message(F.text == "⏰ Muddatlar")
async def muddatlar(m: Message):
    t, k = dues_view(m.from_user.id)
    await m.answer(t, reply_markup=k)


@rt.message(Command("bekor"))
async def bekor(m: Message):
    o = st.last_op(m.from_user.id)
    if not o:
        return await m.answer("Bekor qiladigan yozuv yo'q.")
    await undo_msg(m.from_user.id, o["id"], lambda t, k: m.answer(t, reply_markup=k))


async def undo_msg(uid, oid, send):
    o = st.undo(uid, oid)
    p = st.person(uid, o["person_id"])
    name = E(p["name"])
    t = (f"↩️ <b>Bekor qilindi</b>\n<s>{name}: {kind_text(o['kind'], name)} {fmt(o['amount'], o['cur'])}</s>"
         + ("\n(yangi qo'shilgan odam ham olib tashlandi)" if p["deleted"] else "")
         + "\n━━━━━━━━━━\n" + "\n".join(bal_lines(name, st.bal(uid, p["id"]))))
    await send(t, kb([("♻️ Qaytarish", f"ru:{oid}")]))


@rt.message(F.photo)
async def photo(m: Message):
    uid, fid = m.from_user.id, m.photo[-1].file_id
    if m.caption:
        return await handle_text(m, m.caption, photo=fid)
    o = st.last_op(uid)
    if not o or (now() - datetime.fromisoformat(o["created"])).total_seconds() > 1800:
        return await m.answer("📎 Rasmni qaysi yozuvga biriktiray? Rasm ostiga yozuvni izoh qilib yuboring, "
                              "masalan: <code>Ali 500k berdim</code>")
    st.attach_photo(uid, o["id"], fid)
    p = st.person(uid, o["person_id"])
    await m.answer(f"📎 Rasm <b>{E(p['name'])}</b> — {SHORT[o['kind']]} {fmt(o['amount'], o['cur'])} yozuviga biriktirildi.",
                   reply_markup=kb([("↩️ Olib tashlash", f"pu:{o['id']}")]))


@rt.message(F.text)
async def text_msg(m: Message):
    uid, text = m.from_user.id, m.text.strip()
    aw = AWAIT.pop(uid, None)
    if aw:
        kind, val = aw
        if kind == "due":
            d = parse_due_only(text, today())
            if not d:
                AWAIT[uid] = aw
                return await m.answer("📅 Sanani tushunmadim. Masalan: <code>25.12</code>, <code>ertaga</code>, <code>2 haftaga</code>")
            st.set_due(uid, val, d)
            return await m.answer(f"📅 <b>{E(st.person(uid, val)['name'])}</b>: muddat {dfmt(d)} ({days_word(d)})")
        if kind == "name":
            name = text[:64]
            if any(p["name"].lower() == name.lower() and p["id"] != val for p in st.people(uid)):
                AWAIT[uid] = aw
                return await m.answer("Bu ism band — boshqa ism yozing (masalan familiyasi bilan).")
            st.rename(uid, val, name)
            t, k = card_view(uid, val)
            return await m.answer("✏️ Ism o'zgartirildi.\n\n" + t, reply_markup=k)
        if kind == "dname" and val in PEND:
            d = PEND[val]["d"]
            mt = st.match(uid, text.split())
            if mt["st"] == "one":
                d["pid"] = mt["p"]["id"]
            else:
                d["pid"], d["new"] = None, name_guess(text.split())[0] or text[:64]
            d["mode"], d["n"] = None, 0
            t, k, oid = advance(d, val)
            if oid is not None:
                PEND.pop(val, None)
            return await m.answer(t, reply_markup=k)
        if kind == "bname" and val in PEND:
            mt = st.match(uid, text.split())
            base = ("p", mt["p"]["id"], mt["p"]["name"]) if mt["st"] == "one" else \
                ("new", name_guess(text.split())[0] or text[:64], name_guess(text.split())[0] or text[:64])
            return await start_batch(m, uid, PEND[val]["batch"], base, val)
    await handle_text(m, text)


# ======================= tugmalar
@rt.callback_query()
async def on_cb(c: CallbackQuery):
    uid = c.from_user.id
    if not allowed(c.from_user):
        return await c.answer("Ruxsat yo'q", show_alert=True)
    a = (c.data or "").split(":")
    cmd = a[0]
    try:
        await route(c, uid, cmd, a)
    finally:
        try:
            await c.answer()
        except TelegramBadRequest:
            pass


async def route(c: CallbackQuery, uid, cmd, a):
    if cmd in ("p", "a", "k", "r"):
        pd = PEND.get(a[1])
        if not pd or pd["uid"] != uid:
            return await edit(c, "⌛ Bu so'rov eskirgan — qaytadan yozing.")
        d = pd["d"]
        if cmd == "p":
            if a[2] == "type":
                AWAIT[uid] = ("dname", a[1])
                return await edit(c, "✍️ Ismini yozing:")
            if a[2] == "new":
                d["pid"] = None
            else:
                d["pid"] = int(a[2])
                if len(a) > 3:
                    d["n"], d["hint"] = 0, None
            d["mode"] = None
        elif cmd == "a":
            if a[2] == "k":
                d["amount"], d["cur"] = d["amount"] * 1000, "UZS"
            else:
                d["cur"] = "USD" if a[2] == "usd" else "UZS"
            d["unsure"] = False
        elif cmd == "k":
            d["kind"] = a[2]
        elif cmd == "r":
            d["rdir" if a[2] in ("plus", "minus") else "rfix"] = a[2]
        t, k, oid = advance(d, a[1])
        if oid is not None:
            PEND.pop(a[1], None)
        return await edit(c, t, k)
    if cmd == "u":
        return await undo_msg(uid, int(a[1]), lambda t, k: edit(c, t, k))
    if cmd == "ru":
        o = st.undo(uid, int(a[1]), redo=True)
        t, k = op_view(uid, o["id"], head="♻️ <b>Qaytarildi</b>")
        return await edit(c, t, k)
    if cmd in ("ug", "rug"):
        n = st.undo_grp(uid, a[1], redo=cmd == "rug")
        if cmd == "ug":
            return await edit(c, f"↩️ <b>{n} ta yozuv bekor qilindi.</b>", kb([("♻️ Qaytarish", f"rug:{a[1]}")]))
        return await edit(c, f"♻️ <b>{n} ta yozuv qaytarildi.</b>", kb([("↩️ Bekor qilish", f"ug:{a[1]}")]))
    if cmd == "c":
        t, k = card_view(uid, int(a[1]))
        return await c.message.answer(t, reply_markup=k)
    if cmd == "cb":
        t, k = card_view(uid, int(a[1]))
        return await edit(c, t, k)
    if cmd == "d":
        t, k = due_menu(uid, int(a[1]))
        return await c.message.answer(t, reply_markup=k)
    if cmd in ("dd", "dn"):
        pid = int(a[1])
        d = date.fromisoformat(a[2]) if cmd == "dd" else None
        st.set_due(uid, pid, d)
        name = E(st.person(uid, pid)["name"])
        return await edit(c, f"📅 <b>{name}</b>: " + (f"muddat {dfmt(d)} ({days_word(d)})" if d else "muddat olib tashlandi"))
    if cmd == "dw":
        AWAIT[uid] = ("due", int(a[1]))
        return await edit(c, "✍️ Sanani yozing: <code>25.12</code>, <code>ertaga</code>, <code>2 haftaga</code>, <code>mart oxiri</code>")
    if cmd == "s":
        pid = int(a[1])
        p = st.person(uid, pid)
        return await c.message.answer(f"✅ <b>{E(p['name'])}</b> bilan hisob to'liq yopilsinmi?\n"
                                      + "\n".join(bal_lines(E(p["name"]), st.bal(uid, pid)))
                                      + "\nQoldiq «qaytarildi» deb yoziladi.",
                                      reply_markup=kb([("✅ Ha, yopilsin", f"s2:{pid}"), ("Yo'q", "noop")]))
    if cmd == "s2":
        pid = int(a[1])
        grp = "s" + secrets.token_hex(3)
        for cur, v in st.bal(uid, pid).items():
            st.add_op(uid, pid, "repaid" if v > 0 else "i_repaid", abs(v), cur, note="to'liq yopildi", grp=grp)
        return await edit(c, f"🎉 <b>{E(st.person(uid, pid)['name'])}</b> bilan hisob yopildi.",
                          kb([("↩️ Bekor qilish", f"ug:{grp}")]))
    if cmd == "h":
        pid, page = int(a[1]), int(a[2])
        p = st.person(uid, pid)
        ops = st.ops_of(uid, pid, 20, page * 20)
        n = st.count_ops(uid, pid)
        t = f"📜 <b>{E(p['name'])}</b> — tarix ({n} ta)\n\n" + ("\n".join(op_line(o) for o in ops) or "Yozuv yo'q")
        nav = ([("⬅️", f"h:{pid}:{page - 1}")] if page else []) + ([("➡️", f"h:{pid}:{page + 1}")] if (page + 1) * 20 < n else [])
        return await edit(c, t, kb(nav, [("👤 Karta", f"cb:{pid}")]))
    if cmd == "f":
        ph = st.photos(uid, int(a[1]))
        if ph:
            media = [InputMediaPhoto(media=o["photo"], caption=f"{dfmt(o['day'])} {SHORT[o['kind']]} {fmt(o['amount'], o['cur'])}")
                     for o in ph]
            return await c.bot.send_media_group(c.message.chat.id, media)
        return
    if cmd == "pu":
        st.attach_photo(uid, int(a[1]), None)
        return await edit(c, "📎 Rasm olib tashlandi.")
    if cmd == "n":
        AWAIT[uid] = ("name", int(a[1]))
        return await c.message.answer(f"✏️ <b>{E(st.person(uid, int(a[1]))['name'])}</b> uchun yangi ismni yozing:")
    if cmd == "x":
        p = st.person(uid, int(a[1]))
        return await c.message.answer(f"🗑 <b>{E(p['name'])}</b> va uning barcha yozuvlari o'chirilsinmi?",
                                      reply_markup=kb([("🗑 Ha, o'chirilsin", f"x2:{p['id']}"), ("Yo'q", "noop")]))
    if cmd in ("x2", "xr"):
        pid = int(a[1])
        st.delete_person(uid, pid, restore=cmd == "xr")
        name = E(st.person(uid, pid)["name"])
        if cmd == "x2":
            return await edit(c, f"🗑 <b>{name}</b> o'chirildi.", kb([("♻️ Qaytarish", f"xr:{pid}")]))
        t, k = card_view(uid, pid)
        return await edit(c, "♻️ Qaytarildi.\n\n" + t, k)
    if cmd == "pl":
        t, k = list_view(uid, int(a[1]), a[2] == "1")
        return await edit(c, t, k)
    if cmd == "dl":
        t, k = dues_view(uid)
        return await c.message.answer(t, reply_markup=k)
    if cmd in ("bc", "bf"):
        pb = PEND.get(a[1])
        if not pb or pb["uid"] != uid:
            return await edit(c, "⌛ Bu import eskirgan — matnni qayta yuboring.")
        t, k = batch_commit(uid, a[1], cmd == "bf")
        return await edit(c, t, k)
    if cmd == "bx":
        PEND.pop(a[1], None)
        AWAIT.pop(uid, None)
        return await edit(c, "❌ Import bekor qilindi.")
    if cmd == "bp":
        pb = PEND.get(a[1])
        if not pb:
            return await edit(c, "⌛ Bu import eskirgan — matnni qayta yuboring.")
        AWAIT.pop(uid, None)
        p = st.person(uid, int(a[2]))
        await c.message.delete()
        return await start_batch(c.message, uid, pb["batch"], ("p", p["id"], p["name"]), a[1])
    if cmd in ("ua", "un"):
        if not (st.user(uid) or {})["is_admin"]:
            return
        tid = int(a[1])
        if cmd == "ua":
            st.x("UPDATE users SET allowed=1 WHERE id=?", tid)
            try:
                await c.bot.send_message(tid, "✅ Ruxsat berildi! /start ni bosing.")
            except Exception:
                pass
            return await edit(c, (c.message.html_text or "") + "\n\n✅ Ruxsat berildi.")
        return await edit(c, (c.message.html_text or "") + "\n\n❌ Rad etildi.")


# ======================= fon ishlari: kurs, eslatma, zaxira
async def refresh_rate():
    if st.meta("rate_try") and time.time() - float(st.meta("rate_try")) < 3600 and st.rate()[0]:
        return
    st.meta("rate_try", time.time())
    try:
        conn = aiohttp.TCPConnector(family=socket.AF_INET)
        async with aiohttp.ClientSession(connector=conn, timeout=aiohttp.ClientTimeout(total=15)) as s:
            async with s.get("https://cbu.uz/uz/arkhiv-kursov-valyut/json/USD/") as r:
                js = await r.json(content_type=None)
        st.set_rate(today().isoformat(), "USD", float(js[0]["Rate"]))
    except Exception as e:
        log.warning("kurs olinmadi: %s", e)


async def run_reminders(bot: Bot):
    for u in st.users_allowed():
        uid = u["id"]
        for p in st.people(uid):
            if not p["due"]:
                continue
            b = st.bal(uid, p["id"])
            if not b:
                continue
            n = days_left(p["due"])
            stage = due_stage(n)
            if not stage or stage == p["due_stage"]:
                continue
            head = (f"⏰ <b>Muddatga {n} kun qoldi</b>" if n > 0 else "⏰ <b>Muddat — bugun</b>" if n == 0
                    else f"⚠️ <b>Muddat {-n} kun o'tdi</b>")
            t = f"{head}\n👤 <b>{E(p['name'])}</b>\n" + "\n".join(bal_lines(E(p["name"]), b)) + f"\n📅 {dfmt(p['due'])}"
            try:
                await bot.send_message(uid, t, reply_markup=kb([("✅ Hisobni yopish", f"s:{p['id']}"),
                                                                ("📅 Muddatni surish", f"d:{p['id']}")],
                                                               [("👤 Karta", f"c:{p['id']}")]))
                st.x("UPDATE people SET due_stage=? WHERE id=?", stage, p["id"])
            except Exception as e:
                log.warning("eslatma yuborilmadi %s: %s", uid, e)


async def run_backup(bot: Bot):
    last = st.one("SELECT MAX(id) m FROM log")["m"] or 0
    if str(last) == st.meta("backup_log"):
        return
    os.makedirs(BK, exist_ok=True)
    path = os.path.join(BK, f"qarz-{today().strftime('%Y%m%d')}.db")
    st.backup(path)
    for old in sorted(os.listdir(BK))[:-14]:
        os.remove(os.path.join(BK, old))
    np_ = st.one("SELECT COUNT(*) c FROM people WHERE deleted IS NULL")["c"]
    no = st.one("SELECT COUNT(*) c FROM ops WHERE deleted IS NULL")["c"]
    await bot.send_document(OWNER, FSInputFile(path), caption=f"💾 Zaxira {dfmt(today())}: {np_} odam, {no} yozuv",
                            disable_notification=True)
    st.meta("backup_log", last)


async def ticker(bot: Bot):
    while True:
        try:
            t, dkey = now(), today().isoformat()
            if t.hour >= int(CFG.get("remind_hour", 9)) and st.meta("remind_day") != dkey:
                st.meta("remind_day", dkey)
                await refresh_rate()
                await run_reminders(bot)
            if t.hour >= int(CFG.get("backup_hour", 3)) and st.meta("backup_day") != dkey:
                st.meta("backup_day", dkey)
                await run_backup(bot)
        except Exception:
            log.exception("ticker")
        await asyncio.sleep(60)


def build_dp():
    dp = Dispatcher()
    dp.include_router(rt)
    return dp


async def main():
    logging.basicConfig(filename=os.path.join(HERE, "bot.log"), level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    session = AiohttpSession()
    session._connector_init["family"] = socket.AF_INET          # serverda IPv6 osilib qoladi
    bot = Bot(CFG["token"], session=session, default=DefaultBotProperties(parse_mode="HTML"))
    await bot.set_my_commands([BotCommand(command="holat", description="Umumiy holat"),
                               BotCommand(command="odamlar", description="Odamlar ro'yxati"),
                               BotCommand(command="muddatlar", description="Muddatlar"),
                               BotCommand(command="bekor", description="Oxirgi yozuvni bekor qilish"),
                               BotCommand(command="yordam", description="Qanday yoziladi")])
    if CFG.get("web_port"):
        from web import start_web
        await start_web(st, CFG["token"], bot, port=int(CFG["web_port"]))
        log.info("mini app: 127.0.0.1:%s", CFG["web_port"])
    if WEBAPP:
        await bot.set_chat_menu_button(menu_button=MenuButtonWebApp(text="Daftar", web_app=WebAppInfo(url=WEBAPP)))
    asyncio.create_task(ticker(bot))
    log.info("bot ishga tushdi")
    await build_dp().start_polling(bot, allowed_updates=["message", "callback_query"])


if __name__ == "__main__":
    asyncio.run(main())
