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
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.filters import Command, CommandStart
from aiogram.types import (BotCommand, BufferedInputFile, CallbackQuery, FSInputFile, InlineKeyboardButton, InlineKeyboardMarkup,
                           InputMediaPhoto, KeyboardButton, MenuButtonWebApp, Message, ReactionTypeEmoji, ReplyKeyboardMarkup,
                           WebAppInfo)

from core import (CURS, SIGN, Store, bal_lines, bal_short, build_plan, commit_batch, days_left, days_word, decide, dfmt,
                  due_stage, fmt, kind_text, now, per_minor, plan_batch, plan_sign, to_minor, today)
import premium
from parse import R_CASH, add_months, name_guess, norm, parse, parse_due_only, parse_own, parse_plan_only, parse_rate
from report import build_xlsx, month_name, month_text, pay_lines, shift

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
YOZGAN = {}     # yozuv yoki import -> (uid, xabar raqami); bekor qilinsa undagi ✍ ham olinadi (xotirada)
AWAIT = {}      # uid -> (holat, qiymat): due / name / dname / bname / ipay / imove / plan / cash / kurs

SHORT = {"lend": "⬆️ berdingiz", "borrow": "⬇️ oldingiz", "repaid": "↩️ qaytardi", "i_repaid": "↪️ qaytardingiz"}
MENU = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="📊 Holat"), KeyboardButton(text="📒 Odamlar"), KeyboardButton(text="💵 Pulim")],
                                     [KeyboardButton(text="⏰ Muddatlar"), KeyboardButton(text="🗓 Hisobot")],
                                     [KeyboardButton(text="📄 Excel"), KeyboardButton(text="❓ Yordam")]],
                           resize_keyboard=True, input_field_placeholder="Masalan: Ali 500k berdim")
MENU_V = "3"                   # tugmalar o'zgarsa oshiriladi — har kimga keyingi xabarida yangi menyu boradi
HELP = """<b>Qanday yoziladi</b> — oddiy gap bilan:
<code>Ali 500k berdim</code> — Ali sizga qarz
<code>Validan 200$ oldim</code> — siz Valiga qarz
<code>Ali 300 ming qaytardi</code>
<code>Dilshodga 1 mln qaytardim</code>
<code>Ali 500k berdim 20.12 gacha</code> — muddat bilan
<code>+Sardor 50$ telefon uchun</code> — «+» menga qarz, «-» men oldim
<code>Ali 1000$ qoldi</code> — qoldiqni tekshirish yoki tuzatish
<code>Ali</code> — Ali kartasi

<b>Bo'lib to'lash</b> — har oy bir xil summadan:
<code>Ali 1000$ berdim 6 oyga bo'lib</code>
<code>Ali 1000$ berdim 6 oyga bo'lib har oy 25 da</code>
<code>Ali 1000$ berdim oyiga 200$ dan</code>
<code>Ali 1000$ berdim 24.06 gacha har oy bo'lib</code>
Jadval o'zi tuziladi, har to'lovdan oldin eslatma keladi, qaytgan pul eng yaqin sanadan yopib boradi. Eski qarzni ham bo'lish mumkin: odam kartasida «📆 Bo'lib to'lash».

<b>O'zingizdagi pul</b> — asosiy qoldiqni bilish uchun (haq − qarz + pulingiz):
<code>naqd 500$</code> — hozir menda shuncha bor (<code>naqd 500$ va 2 mln</code> ham bo'ladi)
<code>kirim 200$ oylik</code>, <code>chiqim 50k bozor</code>
Keyin qarz bersangiz yoki pul qaytsa, bu summa o'zi o'zgaradi.
<code>o'zimdagi pul 12 mln kurs 12000</code> — ikkalasi birdan ham bo'ladi
<code>kurs 12000</code> — so'm va dollarni o'z kursingizda qo'shish (<code>kurs mb</code> — yana Markaziy bank)

<b>Summa:</b> 500k, 500 ming, 1,5 mln, 2 500 000, $200, 200 dollar
<b>Muddat:</b> 20.12 gacha, ertaga, 1 haftaga, 2 oyga, yanvar oxiri
<b>Eski sana:</b> qator boshida — <code>01.11 Ali 500k berdim</code>
<b>Ko'p qator</b> bitta xabarda — hammasi birdan kiritiladi (ismsiz qatorlar oldingi odamniki).
<b>Rasm</b> (chek, tilxat) yuborsangiz — oxirgi yozuvga biriktiriladi.

Har yozuvdan keyin <b>↩️ Bekor qilish</b> tugmasi bor. /bekor — oxirgi yozuvni bekor qilish.
/hisobot — oylik hisobot (har oyning 1-kuni o'zi ham keladi), /excel — daftar Excel faylda."""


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


BAYRAM = "5046509860389126442"        # 🎉 xabar effekti, faqat shaxsiy chatda va faqat yangi xabarda chiqadi


def yopildi(text):
    return "hisob yopildi" in text.lower()


async def javob(m: Message, text, markup=None):
    """Oddiy javob; hisob yopilgan bo'lsa ekranda 🎉 effekti bilan."""
    if yopildi(text):
        try:
            return await m.answer(text, reply_markup=markup, message_effect_id=BAYRAM)
        except TelegramBadRequest as e:
            if "effect" not in str(e).lower():
                raise
    return await m.answer(text, reply_markup=markup)


async def belgila(bot: Bot, nima, xabar=None, emoji="✍"):
    """Yozuv saqlangani odamning o'z xabarida ham ko'rinadi. emoji=None bo'lsa olib tashlanadi. O'tmasa ish to'xtamaydi."""
    if xabar:
        YOZGAN[nima] = xabar
        while len(YOZGAN) > 500:
            YOZGAN.pop(next(iter(YOZGAN)))
    if nima not in YOZGAN:
        return
    uid, mid = YOZGAN[nima]
    try:
        await bot.set_message_reaction(uid, mid, reaction=[ReactionTypeEmoji(emoji=emoji)] if emoji else [])
    except TelegramAPIError as e:
        log.info("reaksiya qo'yilmadi: %s", e)


def tugma(yozuv):
    """Pastki tugma bosilgani. Premium belgi qo'yilgan tugmaning yozuvi emojisiz keladi."""
    return F.text.in_({yozuv, yozuv.split(" ", 1)[1]})


async def edit(c: CallbackQuery, text, markup=None):
    if yopildi(text):                    # effekt uchun eski xabar o'rniga yangisi yuboriladi
        await javob(c.message, text, markup)
        try:
            await c.message.delete()
        except TelegramBadRequest:
            pass
        return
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
    sched = st.schedule(uid, p["id"])
    nx = next((i for i in sched if i["rest"]), None)
    if o["kind"] in ("lend", "borrow") and st.one("SELECT 1 FROM plans WHERE op_id=? AND deleted IS NULL", oid) and nx:
        lines += sched_lines([i for i in sched if i["cur"] == o["cur"]], 12)
    elif nx:
        lines.append(next_line(nx))
    elif sched and SIGN[o["kind"]] == -sched[-1]["dir"]:
        lines.append("📆 Bo'lib to'lash tugadi — hammasi to'landi")
    elif p["due"]:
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
    csh = cash_effect(uid, o)
    if csh:
        lines.append(csh[0])
    return "\n".join(lines), kb([("↩️ Bekor qilish", f"u:{oid}"), ("📆 Jadval", f"v:{p['id']}") if nx else ("📅 Muddat", f"d:{p['id']}")],
                                [("📆 Bo'lib to'lash", f"pn:{p['id']}:{o['cur']}")] if not nx and b.get(o["cur"]) and o["kind"] in ("lend", "borrow") else None,
                                [(f"👤 {p['name'][:28]}", f"c:{p['id']}")], [csh[1]] if csh else None)


# ---------- o'zidagi pul
def cash_effect(uid, o):
    """Yozuv o'zidagi pulga qanday ta'sir qilgani: (matn, tugma) yoki None (pul kiritilmagan / eski sanali yozuv)."""
    c = st.cash(uid).get(o["cur"])
    if not c or o["id"] <= c["after"] or o["day"] < c["day"]:
        return None
    if o["nocash"]:
        return f"💵 O'zingizda: {fmt_cash(c['amount'], o['cur'])} (bu yozuv hisoblanmadi)", ("💵 Pulimdan hisobla", f"nc:{o['id']}")
    return (f"💵 O'zingizda: <b>{fmt_cash(c['amount'], o['cur'])}</b> ({fmt(-SIGN[o['kind']] * o['amount'], o['cur'], sign=True)})",
            ("💵 Pulimga tegmasin", f"nc:{o['id']}"))


def fmt_cash(v, cur):
    return ("−" if v < 0 else "") + fmt(v, cur)


def cash_line(uid):
    c = st.cash(uid)
    return "💵 O'zingizda: <b>" + " + ".join(fmt_cash(c[x]["amount"], x) for x in CURS if x in c) + "</b>" if c else None


def total_lines(uid, s):
    """Haq − qarz va (pul kiritilgan bo'lsa) asosiy qoldiq."""
    if s["cash"]:
        out = [f"⚖️ Haq − qarz: {st.in_total(uid, s['net'])}", f"💰 <b>Asosiy qoldiq: {st.in_total(uid, s['total'], eq=s['both'])}</b>"]
    else:
        out = [f"💰 Sof: <b>{st.in_total(uid, s['net'], eq=s['both'])}</b>"]
    return out + ([f"     (1$ = {rate_text(uid)})"] if s["both"] and st.rate_of(uid)[0] else [])


def rate_text(uid):
    r, day, own = st.rate_of(uid)
    return f"{fmt(round(r), 'UZS')}, " + ("sizning kursingiz" if own else f"MB {dfmt(day)}")


def cash_eq(uid, s):
    """O'zidagi pul bitta valyutada, qarzlar boshqasida bo'lsa — yonida ikkinchi valyutadagi qiymati."""
    c = [x for x in CURS if s["cash"].get(x)]
    v = st.conv(uid, s["cash"], "USD" if c == ["UZS"] else "UZS") if s["both"] and len(c) == 1 else None
    return f" (≈ {fmt_cash(v, 'USD' if c == ['UZS'] else 'UZS')})" if v else ""


KURS_ASK = "✍️ 1$ necha so'm deb hisoblaymiz? Yozing: <code>12000</code>"


def rate_view(uid, head=None):
    (r, _, own), (mb, day), s, m = st.rate_of(uid), st.rate("USD"), st.summary(uid), st.main_cur(uid)
    lines = ([head, ""] if head else []) + ["💱 <b>Dollar kursi</b>"]
    lines.append(f"1$ = <b>{rate_text(uid)}</b>" if r else "Hali kurs yo'q — o'zingiznikini kiriting.")
    if own and mb:
        lines.append(f"Markaziy bank: {fmt(round(mb), 'UZS')} ({dfmt(day)})")
    lines += ["", "Kurs faqat so'm va dollarni bitta summaga keltirish uchun. Qarzlar o'z valyutasida qoladi."]
    if s["both"] and r:
        lines += ["━━━━━━━━━━"] + total_lines(uid, s)[:-1]
    return "\n".join(lines), kb([("✏️ O'z kursim", "kr:set")] + ([("🏦 MB kursi", "kr:mb")] if own else []),
                                [("💲 Qoldiqni dollarda ko'rsat", "kr:USD") if m == "UZS" else ("💱 Qoldiqni so'mda ko'rsat", "kr:UZS")])


def rate_apply(uid, parsed):
    """parse_rate natijasi -> (matn, tugmalar)."""
    act, v = parsed
    if act == "set" and not st.set_own_rate(uid, v):
        AWAIT[uid] = ("kurs", 0)
        t, near = f"🤔 1$ = {fmt(round(v), 'UZS')} — bu kursga o'xshamaydi.", st.rate_near(v)
        if near:
            return (f"{t} <b>{fmt(round(near), 'UZS')}</b> demoqchimisiz?",
                    kb([(f"✅ Ha, 1$ = {fmt(round(near), 'UZS')}", f"kr:v:{round(near)}")], [("✏️ Boshqa kurs", "kr:set")]))
        return f"{t} " + KURS_ASK, None
    if act == "mb":
        st.set_own_rate(uid, None)
    return rate_view(uid, {"set": "✅ Kursingiz saqlandi", "mb": "✅ Yana Markaziy bank kursi, har kuni o'zi yangilanadi"}.get(act))


CASH_ASK = {"set": "✍️ Hozir o'zingizda qancha pul bor? Yozing: <code>500$</code>, <code>2 mln</code> yoki <code>500$ va 2 mln</code>",
            "in": "➕ Qancha kirim bo'ldi? Yozing: <code>200$ oylik</code>", "out": "➖ Qancha chiqim bo'ldi? Yozing: <code>50k bozor</code>"}


def cash_view(uid, head=None, undo=None):
    c, s = st.cash(uid), st.summary(uid)
    if not c:
        return ("💵 <b>O'zingizdagi pul</b> hali kiritilmagan.\nKiritsangiz, <b>asosiy qoldiq</b> chiqadi: "
                "sizga qarzlar − sizning qarzingiz + o'zingizdagi pul.\n\n" + CASH_ASK["set"]), \
            kb([("💵 Pulimni kiritaman", "ce:set")])
    lines = ([head, ""] if head else []) + ["💵 <b>O'zingizdagi pul</b>"]
    lines += [f"     <b>{fmt_cash(c[x]['amount'], x)}</b>{cash_eq(uid, s) if c[x]['amount'] else ''}" for x in CURS if x in c]
    if any(v["amount"] < 0 for v in c.values()):
        lines.append("⚠️ Manfiy chiqdi — qaysidir kirim yozilmagan. «Yangilash» bilan hozirgi summani kiriting.")
    moves = sorted(((m, x) for x in c for m in c[x]["moves"]), key=lambda t: t[0][0])
    if moves:
        lines += ["", "<b>Oxirgi harakatlar:</b>"]
        lines += [f"{m[0][8:10]}.{m[0][5:7]} {fmt(m[1], x, sign=True)} · {E(m[2][:40])}" for m, x in moves[-7:][::-1]]
    lines.append("━━━━━━━━━━")
    for mark, t, k in (("🟢", "Sizga qarz", "haq"), ("🔴", "Siz qarzsiz", "qarz")):
        if s[k]:
            lines.append(f"{mark} {t}: " + " + ".join(fmt(s[k][x], x) for x in CURS if s[k].get(x)))
    lines += total_lines(uid, s)
    return "\n".join(lines), kb([("↩️ Bekor qilish", f"cu:{undo}")] if undo else None, [("✏️ Yangilash", "ce:set")] + ([("💱 Kurs", "kr")] if s["both"] else []),
                                [("➕ Kirim", "ce:in"), ("➖ Chiqim", "ce:out")], [("🚫 Pulimni yuritmaslik", "cz")] if not undo else None)


def own_apply(uid, own):
    """parse_own natijasi -> javoblar ro'yxati. Kurs g'alati bo'lsa pul baribir yoziladi, kurs alohida so'raladi."""
    cash, v = own
    good = v is not None and st.set_own_rate(uid, v)
    t, k = cash_apply(uid, cash)
    if good and "sizning kursingiz" not in t:
        t += f"\n💱 1$ = {rate_text(uid)}"
    return [(t, k)] + ([rate_apply(uid, ("set", v))] if v is not None and not good else [])


def cash_apply(uid, parsed):
    """parse_cash natijasini yozadi; birligi noaniq bo'lsa so'raydi. -> (matn, tugmalar)"""
    act, amounts, note = parsed
    bad = next((a for a in amounts if a[2]), None)
    if bad:
        tok, a = token({"uid": uid, "cash": parsed}), bad[0]
        return (f"💵 «{a}» — qaysi summa?", kb([(fmt(to_minor(a * 1000, "UZS"), "UZS"), f"cy:{tok}:k"),
                                                (fmt(to_minor(a, "USD"), "USD"), f"cy:{tok}:usd")]))
    sums = {}
    for a, cur, _ in amounts:
        for c in [cur] if cur else (list(st.cash(uid)) or ["UZS"]) if a == 0 else ["UZS"]:
            sums[c] = sums.get(c, 0) + to_minor(a, c)
    ids = [st.cash_add(uid, act, c, v, note) for c, v in sums.items()]
    what = " + ".join(fmt(v, c) for c, v in sums.items())
    head = {"set": "✅ <b>Pulingiz yangilandi</b>", "in": f"➕ <b>Kirim: {what}</b>", "out": f"➖ <b>Chiqim: {what}</b>"}[act]
    return cash_view(uid, head + (f" · {E(note)}" if note else ""), "-".join(map(str, ids)))


# ---------- bo'lib to'lash ko'rinishlari
def next_line(i):
    part = f" (jami {fmt(i['amount'], i['cur'])} dan)" if i["paid"] else ""
    return f"📆 Keyingi to'lov: <b>{dfmt(i['day'])} — {fmt(i['rest'], i['cur'])}</b>{part}, {days_word(i['day'])}"


def sched_lines(items, limit=16):
    """Bitta valyutadagi to'lovlar ro'yxati; uzun bo'lsa to'langanlari va oxiri yig'iladi."""
    done = [i for i in items if not i["rest"]]
    nx = next((i for i in items if i["rest"]), None)
    lines = [f"📆 <b>Bo'lib to'lash</b> — {len(items)} ta to'lov"]
    hide = {i["id"] for i in done[:-2]} if len(items) > limit else set()
    if hide:
        lines.append(f"✅ dastlabki {len(hide)} ta to'lov yopilgan")
    shown = 0
    for n, i in enumerate(items, 1):
        if i["id"] in hide:
            continue
        if shown >= limit and len(items) - n > 0:
            lines.append(f"… yana {len(items) - n + 1} ta, oxirgisi {dfmt(items[-1]['day'])}")
            break
        shown += 1
        mark = "✅" if not i["rest"] else "⚠️" if days_left(i["day"]) < 0 else "👉" if i is nx else "▫️"
        t = f"{mark} {n}. {dfmt(i['day'])} — {fmt(i['amount'], i['cur'])}"
        if i["rest"] and i["paid"]:
            t += f" (qoldi {fmt(i['rest'], i['cur'])})"
        lines.append(t)
    return lines


def pay_rows(items):
    """Eng yaqin to'lov (va vaqti kelgan bir nechtasi) uchun «To'ladi» tugmalari."""
    left = [i for i in items if i["rest"]]
    if not left:
        return []
    f = left[0]
    same = [i for i in left if (i["cur"], i["dir"]) == (f["cur"], f["dir"])]
    word = "To'ladi" if f["dir"] > 0 else "To'ladim"
    rows = [[(f"✅ {word}: {fmt(f['rest'], f['cur'])}", f"ip:{f['id']}")]]
    now_ = [i for i in same if days_left(i["day"]) <= 0]
    if len(now_) > 1:
        rows.append([(f"✅ {word} hammasini ({len(now_)} ta): {fmt(sum(i['rest'] for i in now_), f['cur'])}", f"ip:{now_[-1]['id']}")])
    return rows


def plan_view(uid, pid, head=None):
    p = st.person(uid, pid)
    items = st.schedule(uid, pid)
    b = st.bal(uid, pid)
    left = [i for i in items if i["rest"]]
    lines = ([head, ""] if head else []) + [f"👤 <b>{E(p['name'])}</b>"]
    if not left:
        return "\n".join(lines + bal_lines(E(p["name"]), b) + ["📆 Bo'lib to'lash jadvali yo'q"]), \
            kb([("📆 Bo'lib to'lash", f"pn:{pid}")] if b else None, [("👤 Karta", f"cb:{pid}")])
    for cur in CURS:
        its = [i for i in items if i["cur"] == cur]
        if not any(i["rest"] for i in its):
            continue
        tot, paid = sum(i["amount"] for i in its), sum(i["paid"] for i in its)
        lines += sched_lines(its) + [f"💵 To'landi: {fmt(paid, cur)} / {fmt(tot, cur)} ({round(paid * 100 / tot)}%)"]
        out = abs(b.get(cur, 0)) - (tot - paid)
        if out > 0:
            lines.append(f"➕ Jadvaldan tashqari qarz: {fmt(out, cur)}")
    lines += ["━━━━━━━━━━"] + bal_lines(E(p["name"]), b) + [next_line(left[0])]
    f = left[0]
    return "\n".join(lines), kb(*pay_rows(items), [("✍️ Boshqa summa", f"iw:{pid}:{f['cur']}"), ("📅 Sanani surish", f"im:{f['id']}")],
                                [("✏️ Qayta bo'lish", f"pn:{pid}:{f['cur']}"), ("❌ Jadvalsiz", f"px:{pid}")], [("👤 Karta", f"cb:{pid}")])


def plan_menu(uid, pid, cur=None):
    """Qarzni necha oyga bo'lishni so'rash."""
    p, b = st.person(uid, pid), st.bal(uid, pid)
    if not b:
        return "⚪ Hisob yopiq — bo'ladigan qarz yo'q.", None
    if not cur or not b.get(cur):
        if len(b) > 1:
            return f"📆 <b>{E(p['name'])}</b> — qaysi qarzni bo'lamiz?", kb(*[[(fmt(b[c], c), f"pn:{pid}:{c}")] for c in CURS if b.get(c)])
        cur = next(iter(b))
    v = abs(b[cur])
    top = None
    if p["due"] and not p["plan_due"]:
        its = build_plan(v, cur, {"last": date.fromisoformat(p["due"])}, today())
        if its:
            top = [(f"📅 {len(its)} oy, oxirgisi {dfmt(p['due'])}", f"pm:{pid}:{cur}:L")]
    btn = [(f"{n} oy", f"pm:{pid}:{cur}:{n}") for n in (2, 3, 4, 5, 6, 8, 10, 12)]
    return (f"📆 <b>{E(p['name'])}</b> — <b>{fmt(v, cur)}</b> ni necha oyga bo'lamiz?\n"
            "Boshqacha bo'lsa yozing: <code>9 oy har oy 25 da</code> yoki <code>oyiga 200$ dan</code>",
            kb(top, btn[:4], btn[4:], [("✍️ O'zim yozaman", f"pw:{pid}:{cur}")]))


def make_plan(uid, pid, cur, spec):
    """Jadval tuzadi. Oldin jadval bo'lgan va yangi sana aytilmagan bo'lsa — to'lov kuni avvalgidek qoladi."""
    nx = next((i for i in st.schedule(uid, pid) if i["rest"] and i["cur"] == cur), None)
    if nx and not any(spec.get(k) for k in ("first", "last", "day")):
        d = date.fromisoformat(nx["day"])
        spec = dict(spec, **({"first": d} if d > today() else {"day": d.day}))
    return st.make_plan(uid, pid, cur, spec)


def move_menu(uid, iid):
    it = st.item(uid, iid)
    d = max(today(), date.fromisoformat(it["day"]))
    opts = [("+3 kun", d + timedelta(days=3)), ("+1 hafta", d + timedelta(days=7)), ("+2 hafta", d + timedelta(days=14)), ("+1 oy", add_months(d, 1))]
    btn = [(f"{t} ({x.strftime('%d.%m')})", f"is:{iid}:{x.isoformat()}") for t, x in opts]
    return (f"📅 <b>{E(st.person(uid, it['person_id'])['name'])}</b>: {dfmt(it['day'])} dagi to'lovni qachonga suramiz?",
            kb(btn[:2], btn[2:], [("⏭ Hammasini 1 oyga surish", f"ia:{iid}")],
               [("✍️ Sana yozaman", f"iy:{iid}"), ("⬅️ Jadval", f"vb:{it['person_id']}")]))


def pay_item(uid, iid):
    """«To'ladi» tugmasi: shu to'lovgacha bo'lgan qoldiqni qaytarish qilib yozadi. -> (matn, tugmalar)."""
    it = st.item(uid, iid)
    if not it:
        return "Bu to'lov topilmadi.", None
    pid = it["person_id"]
    left = [i for i in st.schedule(uid, pid) if i["rest"] and (i["cur"], i["dir"]) == (it["cur"], it["dir"])]
    pos = next((n for n, i in enumerate(left) if i["id"] == iid), None)
    if pos is None:
        return plan_view(uid, pid, "👌 Bu to'lov allaqachon yopilgan.")
    amount, before = sum(i["rest"] for i in left[:pos + 1]), st.bal(uid, pid).get(it["cur"], 0)
    oid = st.add_op(uid, pid, "repaid" if it["dir"] > 0 else "i_repaid", amount, it["cur"], note="bo'lib to'lash", src="jadval")
    return op_view(uid, oid, before=before)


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
    sched = st.schedule(uid, pid)
    nx = next((i for i in sched if i["rest"]), None)
    if nx:
        its = [i for i in sched if i["cur"] == nx["cur"]]
        lines += [next_line(nx), f"      {sum(not i['rest'] for i in its)} / {len(its)} to'lov yopilgan, oxirgisi {dfmt(its[-1]['day'])}"]
    else:
        lines.append(f"📅 Muddat: {dfmt(p['due'])} ({days_word(p['due'])})" if p["due"] else "📅 Muddat yo'q")
    ops = st.ops_of(uid, pid, 8)
    if ops:
        lines += ["", "<b>Oxirgi yozuvlar:</b>"] + [op_line(o) for o in ops]
        n = st.count_ops(uid, pid)
        if n > len(ops):
            lines.append(f"… jami {n} ta yozuv")
    nph = len(st.photos(uid, pid))
    return "\n".join(lines), kb(
        *(pay_rows(sched)[:1] if nx else []),
        [("✅ Hisobni yopish", f"s:{pid}"), ("📆 Jadval", f"vb:{pid}") if nx else ("📅 Muddat", f"d:{pid}")] if b else [("📅 Muddat", f"d:{pid}")],
        [("📆 Bo'lib to'lash", f"pn:{pid}")] if b and not nx else None,
        [("📜 Tarix", f"h:{pid}:0")] + ([(f"📎 Cheklar ({nph})", f"f:{pid}")] if nph else []),
        [("✏️ Ismi", f"n:{pid}"), ("🗑 O'chirish", f"x:{pid}")])


def list_view(uid, page=0, closed=False):
    allb = st.all_bal(uid)
    ppl = st.people(uid)
    r = st.rate_of(uid)[0] or 12000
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
    lines = ["📊 <b>Umumiy holat</b>"]
    if s["haq"]:
        lines.append(f"\n🟢 <b>Sizga qarzdorlar</b> — {s['nh']} kishi")
        lines += [f"     {fmt(s['haq'][c], c)}" for c in CURS if s["haq"].get(c)]
    if s["qarz"]:
        lines.append(f"\n🔴 <b>Sizning qarzingiz</b> — {s['nq']} kishi")
        lines += [f"     {fmt(s['qarz'][c], c)}" for c in CURS if s["qarz"].get(c)]
    if not s["haq"] and not s["qarz"]:
        lines.append("\nHech kim qarz emas, siz ham hech kimga qarz emassiz. 👌")
    if s["cash"]:
        lines.append("\n💵 <b>O'zingizda</b>")
        lines += [f"     {fmt_cash(s['cash'][c], c)}{cash_eq(uid, s) if s['cash'][c] else ''}" for c in CURS if c in s["cash"]]
    ask = [("💵 Pulim", "cs") if s["cash"] else ("💵 O'zimdagi pulni kiritish", "ce:set")] + ([("💱 Kurs", "kr")] if s["cash"] and s["both"] else [])
    if not s["haq"] and not s["qarz"] and not s["cash"]:
        return "\n".join(lines), kb(ask, app_row())
    lines += ["━━━━━━━━━━"] + total_lines(uid, s)
    if s["over"] or s["soon"]:
        lines.append(f"⏰ Muddati o'tgan: {s['over']} · 7 kun ichida: {s['soon']}")
    return "\n".join(lines), kb([("📒 Odamlar", "pl:0:0"), ("⏰ Muddatlar", "dl")], ask, app_row())


def dues_view(uid):
    allb = st.all_bal(uid)
    ppl = sorted([p for p in st.people(uid) if p["due"] and p["id"] in allb], key=lambda p: p["due"])
    if not ppl:
        return "⏰ Muddat qo'yilgan ochiq qarz yo'q.", None
    lines = ["⏰ <b>Muddatlar</b>"]
    for p in ppl:
        n, b = days_left(p["due"]), allb[p["id"]]
        mark = "⚠️" if n < 0 else "🔔" if n <= 3 else "📅"
        left = [i for i in st.schedule(uid, p["id"]) if i["rest"]]
        if left:                                     # jadvalda: vaqti kelganlari yoki eng yaqini
            due = [i for i in left if days_left(i["day"]) <= 0] or left[:1]
            what = {}
            for i in due:
                what[i["cur"]] = what.get(i["cur"], 0) + i["dir"] * i["rest"]
            txt = bal_short(what) + (f", {len(due)} ta to'lov" if len(due) > 1 else "") + f" · jami {bal_short(b)}"
        else:
            txt = bal_short(b)
        side = "🟢" if all(v > 0 for v in b.values()) else "🔴" if all(v < 0 for v in b.values()) else "🟡"
        lines.append(f"{mark} {dfmt(p['due'])} {side} <b>{E(p['name'])}</b> — {txt} ({days_word(p['due'])})")
    soon = st.expected(uid, today(), today() + timedelta(days=30))
    if len(soon) > 1:
        lines += ["", "📆 <b>30 kun ichida</b>", pay_lines(soon, 0)[-1]]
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
             action=e.action, sign=plan_sign(e), plan=e.plan, due=e.due, day=e.opdate, photo=photo, pid=None, new=None, mode=None,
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
    return save(d, "lend" if diff > 0 else "borrow", abs(diff), cur, bal, note, nocash=1)     # bu pul harakati emas


def save(d, kind, minor, cur, bal, note=None, nocash=0):
    uid, fresh = d["uid"], 0
    if not d["pid"]:
        d["pid"], fresh = st.add_person(uid, d["new"]), 1
    note = note or (" ".join(d["tokens"][d["n"]:]) or None)
    oid = st.add_op(uid, d["pid"], kind, minor, cur, d["day"], d["due"], note, d["photo"], d["src"], new_person=fresh,
                    nocash=nocash)
    ask = False
    if d.get("plan") and kind in ("lend", "borrow"):
        items = build_plan(minor, cur, d["plan"], d["day"] or today())
        if items:
            st.add_plan(uid, d["pid"], cur, SIGN[kind], items, op_id=oid, per=per_minor(d["plan"], cur))
        else:
            ask = True
    text, markup = op_view(uid, oid, before=bal)
    if ask:                                          # "bo'lib to'laydi" deyilgan, lekin necha oyga ekani yo'q
        t2, k2 = plan_menu(uid, d["pid"], cur)
        text += "\n\n" + t2
        markup.inline_keyboard = k2.inline_keyboard + [r for r in markup.inline_keyboard if not r[0].callback_data.startswith("pn:")]
    return text, markup, oid


async def handle_text(m: Message, text: str, photo=None):
    uid = m.from_user.id
    lines = [ln for ln in text.splitlines() if ln.strip()]
    own = None if photo else parse_own(" ".join(lines))
    if own and (len(lines) == 1 or own[0][0] == "set"):      # "naqd 12 mln / kurs 12000" ikki qatorda ham bo'ladi
        for t, k in own_apply(uid, own):
            await m.answer(t, reply_markup=k)
        return
    if len(lines) > 1:
        return await start_batch(m, uid, text)
    kurs = None if photo else parse_rate(text)
    if kurs:
        t, k = rate_apply(uid, kurs)
        return await m.answer(t, reply_markup=k)
    d, e, mt = new_draft(uid, text, photo)
    d["xabar"] = (uid, m.message_id)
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
    elif k and not e.action and R_CASH.search(norm(text).lower()):      # "o'zimda ..." deyilgan, lekin gap to'liq tushunilmadi
        own = token({"uid": uid, "cash": ("set", [(e.amount, e.cur, False)], None)})
        k = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="💵 Bu o'zimdagi pul", callback_data=f"cy:{own}:ok")]] + k.inline_keyboard)
    await javob(m, t, k)
    if oid:
        await belgila(m.bot, oid, d["xabar"])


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
                         + (f" · 📆 {len(it['plan'])} ta to'lovga, {dfmt(it['plan'][0][0])} dan" if it.get("plan") else "")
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
        tok = token({"uid": uid, "batch": text, "items": items, "base": base, "xabar": (uid, m.message_id)})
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
                      note=f"tuzatish: qoldiq {fmt(abs(it['want']), it['cur'])} deb yozildi", src=it["line"], grp=tok, nocash=1)
            n += 1
    lines = [f"📥 <b>{n} ta yozuv kiritildi</b>"]
    for pid in touched:
        p = st.person(uid, pid)
        lines += ["", f"👤 <b>{E(p['name'])}</b>"] + bal_lines(E(p["name"]), st.bal(uid, pid))
        if p["due"]:
            lines.append(f"📅 Muddat: {dfmt(p['due'])} ({days_word(p['due'])})")
    hit = grp_cash(uid, tok)
    return "\n".join(lines + (["━━━━━━━━━━", cash_line(uid)] if hit else [])), kb([("↩️ Hammasini bekor qilish", f"ug:{tok}")], hit)


def grp_cash(uid, grp):
    """Guruhdagi yozuvlar o'zidagi pulni o'zgartirgan bo'lsa — «tegmasin» tugmasi qatori."""
    ids = {r["id"] for r in st.q("SELECT id FROM ops WHERE user_id=? AND grp=? AND deleted IS NULL", uid, grp)}
    return [("💵 Pulimga tegmasin", f"ng:{grp}")] if any(m[3] in ids for c in st.cash(uid).values() for m in c["moves"]) else None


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
    st.meta(f"menu:{m.from_user.id}", MENU_V)
    if m.from_user.id == OWNER:          # /start dan oldin yuborilmay qolgan zaxira
        try:
            await run_backup(m.bot)
        except Exception:
            log.exception("start backup")


@rt.message(Command("yordam"))
@rt.message(tugma("❓ Yordam"))
async def help_(m: Message):
    await m.answer(HELP, reply_markup=MENU)
    st.meta(f"menu:{m.from_user.id}", MENU_V)


@rt.message.middleware()
async def new_menu(handler, m: Message, data):
    """Menyu tugmalari yangilangan bo'lsa — odamning keyingi xabaridan so'ng bir marta yangisini beradi."""
    res = await handler(m, data)
    old = st.meta(f"menu:{m.from_user.id}") if m.from_user else MENU_V
    if allowed(m.from_user) and old != MENU_V:
        st.meta(f"menu:{m.from_user.id}", MENU_V)
        await m.answer(("" if old == "2" else "🆕 Qarzni oylarga bo'lish: <code>Ali 1000$ berdim 6 oyga bo'lib</code>. "
                        "Yana 🗓 Hisobot va 📄 Excel qo'shildi.\n")
                       + "🆕 <b>💵 Pulim</b>: o'zingizdagi pulni kiriting, masalan <code>naqd 500$</code> — "
                         "asosiy qoldiq (haq − qarz + pulingiz) chiqadi. Batafsil: /yordam", reply_markup=MENU)
    return res


@rt.message(Command("holat"))
@rt.message(tugma("📊 Holat"))
async def holat(m: Message):
    if not st.rate()[0] or st.rate()[1] != today().isoformat():
        await refresh_rate()
    t, k = summary_view(m.from_user.id)
    await m.answer(t, reply_markup=k)


@rt.message(Command("pulim"))
@rt.message(tugma("💵 Pulim"))
async def pulim(m: Message):
    t, k = cash_view(m.from_user.id)
    if not st.cash(m.from_user.id):
        AWAIT[m.from_user.id] = ("cash", "set")
    await m.answer(t, reply_markup=k)


@rt.message(Command("kurs"))
async def kurs(m: Message):
    t, k = rate_apply(m.from_user.id, parse_rate(m.text.lstrip("/")) or ("show", None))
    await m.answer(t, reply_markup=k)


@rt.message(Command("odamlar"))
@rt.message(tugma("📒 Odamlar"))
async def odamlar(m: Message):
    t, k = list_view(m.from_user.id)
    await m.answer(t, reply_markup=k)


@rt.message(Command("muddatlar"))
@rt.message(tugma("⏰ Muddatlar"))
async def muddatlar(m: Message):
    t, k = dues_view(m.from_user.id)
    await m.answer(t, reply_markup=k)


def report_view(uid, ym):
    cur = today().strftime("%Y-%m")
    t = month_text(st, uid, ym) or f"🗓 <b>{month_name(ym)}</b>\nBu oyda yozuv yo'q."
    first = st.one("SELECT MIN(day) d FROM ops WHERE user_id=? AND deleted IS NULL", uid)["d"]
    nav = [(f"⬅️ {month_name(shift(ym, -1))}", f"mr:{shift(ym, -1)}")] if first and first[:7] < ym else []
    if ym < cur:
        nav.append((f"{month_name(shift(ym, 1))} ➡️", f"mr:{shift(ym, 1)}"))
    return t[:4000], kb(nav, [("📄 Excel", "ex")])


async def send_excel(bot: Bot, uid, pid=None):
    name, data = build_xlsx(st, uid, pid)
    who = f"<b>{E(st.person(uid, pid)['name'])}</b> bilan hisob" if pid else "Qarz daftaringiz"
    await bot.send_document(uid, BufferedInputFile(data, name), caption=f"📄 {who}, {dfmt(today())} holati")


@rt.message(Command("hisobot"))
@rt.message(tugma("🗓 Hisobot"))
async def hisobot(m: Message):
    t, k = report_view(m.from_user.id, today().strftime("%Y-%m"))
    await m.answer(t, reply_markup=k)


@rt.message(Command("excel"))
@rt.message(tugma("📄 Excel"))
async def excel(m: Message):
    if not st.people(m.from_user.id):
        return await m.answer("📄 Daftar hali bo'sh — Excel uchun yozuv yo'q.")
    await send_excel(m.bot, m.from_user.id)


@rt.message(Command("bekor"))
async def bekor(m: Message):
    o = st.last_op(m.from_user.id)
    if not o:
        return await m.answer("Bekor qiladigan yozuv yo'q.")
    await undo_msg(m.from_user.id, o["id"], lambda t, k: m.answer(t, reply_markup=k))
    await belgila(m.bot, o["id"], emoji=None)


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
            if st.next_pay(uid, val):
                t, k = plan_view(uid, val, "📆 Bu qarz bo'lib to'lanadi — sanani jadvaldan suring.")
                return await m.answer(t, reply_markup=k)
            st.set_due(uid, val, d)
            return await m.answer(f"📅 <b>{E(st.person(uid, val)['name'])}</b>: muddat {dfmt(d)} ({days_word(d)})")
        if kind in ("ipay", "imove", "plan", "cash", "kurs"):
            done = await plan_input(m, uid, kind, val, text)
            if done:
                return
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
            await javob(m, t, k)
            return await belgila(m.bot, oid, d.get("xabar")) if oid else None
        if kind == "bname" and val in PEND:
            mt = st.match(uid, text.split())
            base = ("p", mt["p"]["id"], mt["p"]["name"]) if mt["st"] == "one" else \
                ("new", name_guess(text.split())[0] or text[:64], name_guess(text.split())[0] or text[:64])
            return await start_batch(m, uid, PEND[val]["batch"], base, val)
    await handle_text(m, text)


async def plan_input(m: Message, uid, kind, val, text):
    """Jadval uchun yozilgan javob: to'lov summasi, yangi sana yoki bo'lish sharti. False — bu oddiy yozuv ekan."""
    e = parse(text, today())
    if kind in ("ipay", "plan", "cash", "kurs") and (e.action or st.match(uid, e.tokens)["st"] == "one"):
        return False                                   # "Ali 500k berdim" — savolga javob emas
    if kind == "kurs":
        parsed = parse_rate(text, force=True)
        if not parsed:
            return False
        t, k = rate_apply(uid, parsed)
    elif kind == "cash":
        parsed = parse_own(text, val)
        if not parsed:
            if not e.amount or parse_rate(text):                           # umuman boshqa gap — odatdagi yo'l bilan ko'rilsin
                return False
            AWAIT[uid] = (kind, val)
            await m.answer("🤔 Tushunmadim. " + CASH_ASK[val])
            return True
        *first, (t, k) = own_apply(uid, parsed)
        for x, y in first:
            await m.answer(x, reply_markup=y)
    elif kind == "imove":
        d, it = parse_due_only(text, today()), st.item(uid, val)
        if not d or d < today():
            AWAIT[uid] = (kind, val)
            await m.answer("📅 Sanani tushunmadim. Masalan: <code>25.12</code>, <code>ertaga</code>, <code>2 haftaga</code>")
            return True
        st.move_item(uid, val, d)
        t, k = plan_view(uid, it["person_id"], f"📅 To'lov {dfmt(d)} ga surildi.")
    elif kind == "ipay":
        pid, cur = val
        if not e.amount:
            AWAIT[uid] = (kind, val)
            await m.answer("💵 Summani tushunmadim. Masalan: <code>150</code>, <code>500k</code>, <code>100$</code>")
            return True
        c = e.cur or cur
        bal = st.bal(uid, pid).get(c, 0)
        if not bal:
            await m.answer(f"⚪ Bu valyutada ochiq qarz yo'q ({'dollar' if c == 'USD' else 'so`m'}).".replace("`", "'"))
            return True
        minor = to_minor(e.amount * (1000 if e.unsure_amount and c == "UZS" else 1), c)
        oid = st.add_op(uid, pid, "repaid" if bal > 0 else "i_repaid", minor, c, e.opdate, note="bo'lib to'lash", src=text)
        t, k = op_view(uid, oid, before=bal)
        await belgila(m.bot, oid, (uid, m.message_id))
    else:
        pid, cur = val
        spec = parse_plan_only(text, today())
        items = spec and make_plan(uid, pid, cur, spec)
        if not items:
            AWAIT[uid] = (kind, val)
            await m.answer("📆 Tushunmadim. Masalan: <code>6 oy</code>, <code>9 oy har oy 25 da</code>, <code>oyiga 200$ dan</code>")
            return True
        t, k = plan_view(uid, pid, "✅ <b>Jadval tuzildi</b>")
    await javob(m, t, k)
    return True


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
        await edit(c, t, k)
        return await belgila(c.bot, oid, d.get("xabar")) if oid else None
    if cmd == "u":
        await undo_msg(uid, int(a[1]), lambda t, k: edit(c, t, k))
        return await belgila(c.bot, int(a[1]), emoji=None)
    if cmd == "ru":
        o = st.undo(uid, int(a[1]), redo=True)
        t, k = op_view(uid, o["id"], head="♻️ <b>Qaytarildi</b>")
        await edit(c, t, k)
        return await belgila(c.bot, o["id"])
    if cmd in ("ug", "rug"):
        n = st.undo_grp(uid, a[1], redo=cmd == "rug")
        await belgila(c.bot, a[1], emoji="✍" if cmd == "rug" else None)
        if cmd == "ug":
            return await edit(c, f"↩️ <b>{n} ta yozuv bekor qilindi.</b>", kb([("♻️ Qaytarish", f"rug:{a[1]}")]))
        return await edit(c, f"♻️ <b>{n} ta yozuv qaytarildi.</b>", kb([("↩️ Bekor qilish", f"ug:{a[1]}")]))
    if cmd == "c":
        t, k = card_view(uid, int(a[1]))
        return await c.message.answer(t, reply_markup=k)
    if cmd == "cb":
        t, k = card_view(uid, int(a[1]))
        return await edit(c, t, k)
    if cmd in ("d", "dd", "dn", "dw") and st.next_pay(uid, int(a[1])):       # jadvalli qarzda bitta umumiy muddat yo'q
        t, k = plan_view(uid, int(a[1]))
        return await (c.message.answer(t, reply_markup=k) if cmd == "d" else edit(c, t, k))
    if cmd == "cs":
        t, k = cash_view(uid)
        return await c.message.answer(t, reply_markup=k)
    if cmd == "kr":
        act = a[1] if len(a) > 1 else ""
        if act == "set":
            AWAIT[uid] = ("kurs", 0)
            return await c.message.answer(KURS_ASK)
        if act in CURS:
            st.set_main_cur(uid, act)
        if act == "v":
            AWAIT.pop(uid, None)
            t, k = rate_apply(uid, ("set", float(a[2])))
            return await edit(c, t, k)
        t, k = rate_apply(uid, ("mb", None)) if act == "mb" else rate_view(uid)
        return await (edit(c, t, k) if act else c.message.answer(t, reply_markup=k))
    if cmd == "ce" and a[1] in CASH_ASK:
        AWAIT[uid] = ("cash", a[1])
        return await c.message.answer(CASH_ASK[a[1]])
    if cmd == "cy":
        pd = PEND.pop(a[1], None)
        if not pd or pd["uid"] != uid:
            return await edit(c, "⌛ Bu so'rov eskirgan — qaytadan yozing.")
        act, amounts, note = pd["cash"]
        fix = (lambda v: (v * 1000, "UZS", False)) if a[2] == "k" else (lambda v: (v, "USD", False))      # "ok" — hammasi aniq
        t, k = cash_apply(uid, (act, [fix(x[0]) if x[2] else x for x in amounts], note))
        return await edit(c, t, k)
    if cmd == "cu":
        done = [st.cash_undo(uid, int(i)) for i in a[1].split("-")]
        t, k = cash_view(uid, "↩️ Bekor qilindi." if any(done) else "Bu yozuv allaqachon bekor qilingan.")
        return await edit(c, t, k)
    if cmd == "cz":
        ids = [st.cash_add(uid, "off", cur, 0) for cur in st.cash(uid)]
        return await edit(c, "🚫 O'zingizdagi pul endi hisoblanmaydi, holatda faqat qarzlar ko'rinadi.",
                          kb([("↩️ Qaytarish", "cu:" + "-".join(map(str, ids)))]) if ids else None)
    if cmd == "nc":
        o = st.op(uid, int(a[1]))
        if not o or o["deleted"]:
            return await edit(c, "Bu yozuv bekor qilingan.")
        st.set_nocash(uid, [o["id"]], not o["nocash"])
        t, k = op_view(uid, o["id"])
        return await edit(c, t, k)
    if cmd == "ng":
        ids = [r["id"] for r in st.q("SELECT id FROM ops WHERE user_id=? AND grp=?", uid, a[1])]
        st.set_nocash(uid, ids)
        return await edit(c, f"👌 {len(ids)} ta yozuv o'zingizdagi pulga ta'sir qilmaydi.\n{cash_line(uid) or ''}",
                          kb([("↩️ Yozuvlarni bekor qilish", f"ug:{a[1]}")]))
    if cmd in ("v", "vb"):
        t, k = plan_view(uid, int(a[1]))
        return await (c.message.answer(t, reply_markup=k) if cmd == "v" else edit(c, t, k))
    if cmd == "pn":
        t, k = plan_menu(uid, int(a[1]), a[2] if len(a) > 2 else None)
        return await c.message.answer(t, reply_markup=k)
    if cmd == "pm":
        pid, cur = int(a[1]), a[2]
        p = st.person(uid, pid)
        spec = {"last": date.fromisoformat(p["due"])} if a[3] == "L" and p["due"] else {"n": int(a[3])} if a[3].isdigit() else None
        if not spec or not make_plan(uid, pid, cur, spec):
            return await edit(c, "Bu qarzni bunday bo'lib bo'lmadi — qoldiq o'zgargan bo'lishi mumkin.", kb([("👤 Karta", f"cb:{pid}")]))
        t, k = plan_view(uid, pid, "✅ <b>Jadval tuzildi</b>")
        return await edit(c, t, k)
    if cmd == "pw":
        AWAIT[uid] = ("plan", (int(a[1]), a[2]))
        return await c.message.answer("✍️ Qanday bo'lamiz? Yozing:\n<code>9 oy</code>\n<code>6 oy har oy 25 da</code>\n"
                                      "<code>6 oy 25.01 dan boshlab</code>\n<code>oyiga 200$ dan</code>")
    if cmd == "px":
        p = st.person(uid, int(a[1]))
        return await c.message.answer(f"❌ <b>{E(p['name'])}</b>: bo'lib to'lash jadvali olib tashlansinmi?\n"
                                      "Qarz va to'lovlar o'zgarmaydi, oxirgi sana bitta umumiy muddat bo'lib qoladi.",
                                      reply_markup=kb([("❌ Ha, olib tashlansin", f"px2:{p['id']}"), ("Yo'q", "noop")]))
    if cmd == "px2":
        st.drop_plan(uid, int(a[1]))
        t, k = card_view(uid, int(a[1]))
        return await edit(c, "📆 Jadval olib tashlandi.\n\n" + t, k)
    if cmd == "ip":
        t, k = pay_item(uid, int(a[1]))
        return await edit(c, t, k)
    if cmd == "iw":
        AWAIT[uid] = ("ipay", (int(a[1]), a[2]))
        return await c.message.answer("💵 Qancha to'landi? Summani yozing: " + ("<code>150</code>" if a[2] == "USD" else "<code>500k</code>"))
    if cmd in ("im", "is", "ia", "iy"):
        it = st.item(uid, int(a[1]))
        if not it:
            return await edit(c, "Bu to'lov topilmadi.")
        if cmd == "im":
            t, k = move_menu(uid, it["id"])
            return await c.message.answer(t, reply_markup=k)
        if cmd == "iy":
            AWAIT[uid] = ("imove", it["id"])
            return await edit(c, "✍️ Yangi sanani yozing: <code>25.12</code>, <code>ertaga</code>, <code>2 haftaga</code>")
        d = date.fromisoformat(a[2]) if cmd == "is" else add_months(date.fromisoformat(it["day"]), 1)
        st.move_item(uid, it["id"], d, following=cmd == "ia")
        t, k = plan_view(uid, it["person_id"], "📅 Qolgan to'lovlar 1 oyga surildi." if cmd == "ia" else f"📅 To'lov {dfmt(d)} ga surildi.")
        return await edit(c, t, k)
    if cmd == "mr":
        t, k = report_view(uid, a[1])
        return await edit(c, t, k)
    if cmd == "ex":
        return await send_excel(c.bot, uid, int(a[1]) if len(a) > 1 else None)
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
        hit = grp_cash(uid, grp)
        return await edit(c, f"🎉 <b>{E(st.person(uid, pid)['name'])}</b> bilan hisob yopildi." + (f"\n{cash_line(uid)}" if hit else ""),
                          kb([("↩️ Bekor qilish", f"ug:{grp}")], hit))
    if cmd == "h":
        pid, page = int(a[1]), int(a[2])
        p = st.person(uid, pid)
        ops = st.ops_of(uid, pid, 20, page * 20)
        n = st.count_ops(uid, pid)
        t = f"📜 <b>{E(p['name'])}</b> — tarix ({n} ta)\n\n" + ("\n".join(op_line(o) for o in ops) or "Yozuv yo'q")
        nav = ([("⬅️", f"h:{pid}:{page - 1}")] if page else []) + ([("➡️", f"h:{pid}:{page + 1}")] if (page + 1) * 20 < n else [])
        return await edit(c, t, kb(nav, [("👤 Karta", f"cb:{pid}"), ("📄 Excel", f"ex:{pid}")]))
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
        await edit(c, t, k)
        return await belgila(c.bot, a[1], pb.get("xabar"))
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


async def remind_plan(bot: Bot, uid, p, b):
    """Bo'lib to'lash eslatmasi: 3 kun oldin, kuni, ertasi; keyin har hafta faqat eng eski to'lanmagani uchun."""
    items = st.schedule(uid, p["id"])
    left = [i for i in items if i["rest"]]
    fresh = []
    for i in left:
        stage = due_stage(days_left(i["day"]))
        if stage and stage != i["stage"] and (i is left[0] or stage in ("m3", "d0", "p1")):
            fresh.append((i, stage))
    if not fresh:
        return
    days = [days_left(i["day"]) for i, _ in fresh]
    n = 0 if 0 in days else max(days)
    head = (f"⏰ <b>To'lovga {n} kun qoldi</b>" if n > 0 else "⏰ <b>To'lov kuni — bugun</b>" if n == 0
            else f"⚠️ <b>To'lov {-n} kun kechikdi</b>")
    show = [i for i in left if days_left(i["day"]) <= max(n, 0)]
    num = {}
    for i in items:
        num[i["id"]] = f"{sum(x['cur'] == i['cur'] and (x['day'], x['id']) <= (i['day'], i['id']) for x in items)}-to'lov"
    lines = [head, f"👤 <b>{E(p['name'])}</b> " + ("sizga to'laydi:" if show[0]["dir"] > 0 else "— siz to'laysiz:")]
    lines += [f"{'⚠️' if days_left(i['day']) < 0 else '📆'} {num[i['id']]}: {dfmt(i['day'])} — <b>{fmt(i['rest'], i['cur'])}</b>" for i in show[:8]]
    lines += ["━━━━━━━━━━"] + bal_lines(E(p["name"]), b)
    try:
        await bot.send_message(uid, "\n".join(lines), reply_markup=kb(
            *pay_rows(items), [("✍️ Boshqa summa", f"iw:{p['id']}:{left[0]['cur']}"), ("📅 Sanani surish", f"im:{left[0]['id']}")],
            [("📆 Jadval", f"v:{p['id']}"), ("👤 Karta", f"c:{p['id']}")]))
        for i, stage in fresh:
            st.x("UPDATE plan_items SET stage=? WHERE id=?", stage, i["id"])
    except Exception as e:
        log.warning("to'lov eslatmasi yuborilmadi %s: %s", uid, e)


async def run_month_report(bot: Bot, ym):
    """Har oyning boshida o'tgan oy hisoboti — daftarida harakati yoki ochiq qarzi borlarga."""
    for u in st.users_allowed():
        if not month_text(st, u["id"], ym):
            continue
        t, k = report_view(u["id"], ym)
        try:
            await bot.send_message(u["id"], t, reply_markup=k)
        except Exception as e:
            log.warning("oylik hisobot yuborilmadi %s: %s", u["id"], e)


async def run_reminders(bot: Bot):
    for u in st.users_allowed():
        uid = u["id"]
        for p in st.people(uid):
            if not p["due"]:
                continue
            b = st.bal(uid, p["id"])
            if not b:
                continue
            if st.next_pay(uid, p["id"]):
                await remind_plan(bot, uid, p, b)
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
                if t.day <= 3 and st.meta("report_month") != dkey[:7]:
                    st.meta("report_month", dkey[:7])
                    await run_month_report(bot, shift(dkey[:7], -1))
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
    bot.session.middleware(premium.Premium())
    await bot.set_my_commands([BotCommand(command="holat", description="Umumiy holat"),
                               BotCommand(command="pulim", description="O'zimdagi pul va asosiy qoldiq"),
                               BotCommand(command="kurs", description="Dollar kursi: o'zimniki yoki Markaziy bank"),
                               BotCommand(command="odamlar", description="Odamlar ro'yxati"),
                               BotCommand(command="muddatlar", description="Muddatlar"),
                               BotCommand(command="hisobot", description="Oylik hisobot"),
                               BotCommand(command="excel", description="Daftar Excel faylda"),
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
