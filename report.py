"""Oylik hisobot (matn) va Excel fayl. Faqat o'qiydi — bazaga hech narsa yozmaydi."""
import calendar
import html
import io
import re
from datetime import date

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from core import CURS, SIGN, Store, days_left, dfmt, fmt, today
from parse import add_months

MON = ["Yanvar", "Fevral", "Mart", "Aprel", "May", "Iyun", "Iyul", "Avgust", "Sentabr", "Oktabr", "Noyabr", "Dekabr"]
ICON = {"lend": "⬆️", "repaid": "↩️", "borrow": "⬇️", "i_repaid": "↪️"}


def E(v):
    return html.escape(str(v), quote=False)


def month_name(ym):
    return f"{MON[int(ym[5:]) - 1]} {ym[:4]}"


def month_range(ym):
    y, m = int(ym[:4]), int(ym[5:])
    return date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])


def shift(ym, n):
    return add_months(month_range(ym)[0], n).strftime("%Y-%m")


def money(d):
    """{valyuta: summa} -> "1 200 000 so'm + $300"."""
    return " + ".join(fmt(d[c], c) for c in CURS if d.get(c))


def month_data(st: Store, uid, ym):
    a, b = (d.isoformat() for d in month_range(ym))
    names = {p["id"]: p["name"] for p in st.people(uid)}
    start, end, kinds, people = {}, {}, {}, {}
    for o in st.q("SELECT * FROM ops WHERE user_id=? AND deleted IS NULL AND day<=? ORDER BY day, id", uid, b):
        pid, cur, v = o["person_id"], o["cur"], SIGN[o["kind"]] * o["amount"]
        if pid not in names:
            continue
        for box in ([start] if o["day"] < a else []) + [end]:
            box.setdefault(pid, {}).setdefault(cur, 0)
            box[pid][cur] += v
        if o["day"] >= a:
            for box in (kinds.setdefault(o["kind"], {}), people.setdefault(pid, {}).setdefault(o["kind"], {})):
                box[cur] = box.get(cur, 0) + o["amount"]

    def side(box, sign):
        out = {}
        for b_ in box.values():
            for c, v in b_.items():
                if v * sign > 0:
                    out[c] = out.get(c, 0) + abs(v)
        return out
    closed = [names[p] for p in people if not any(end[p].values())]
    return {"names": names, "kinds": kinds, "people": people, "closed": closed,
            "haq": (side(start, 1), side(end, 1)), "qarz": (side(start, -1), side(end, -1))}


def pay_lines(rows, limit=10):
    out = [f"{'🟢' if r['amount'] > 0 else '🔴'} {r['day'][8:10]}.{r['day'][5:7]} {E(r['name'])} — {fmt(r['amount'], r['cur'])}"
           for r in rows[:limit]]
    if len(rows) > limit:
        out.append(f"… yana {len(rows) - limit} ta")
    tot = {s: {} for s in (1, -1)}
    for r in rows:
        box = tot[1 if r["amount"] > 0 else -1]
        box[r["cur"]] = box.get(r["cur"], 0) + abs(r["amount"])
    parts = [f"{t}: <b>{money(tot[s])}</b>" for s, t in ((1, "sizga"), (-1, "sizdan")) if tot[s]]
    return out + ([("Jami " if len(rows) > 1 else "") + " · ".join(parts)] if len(rows) > 1 else [])


def month_text(st: Store, uid, ym):
    """Oylik hisobot matni; ko'rsatadigan narsa bo'lmasa None."""
    d, cur_m = month_data(st, uid, ym), today().strftime("%Y-%m")
    if not d["kinds"] and not any(d["haq"][1]) and not any(d["qarz"][1]):
        return None
    lines = [f"🗓 <b>{month_name(ym)} hisoboti</b>" + (f" — {dfmt(today())} holati" if ym == cur_m else "")]
    title = {"lend": "Berganingiz", "repaid": "Sizga qaytgani", "borrow": "Olganingiz", "i_repaid": "Qaytarganingiz"}
    if d["kinds"]:
        lines += [""] + [f"{ICON[k]} {t}: <b>{money(d['kinds'][k])}</b>" for k, t in title.items() if d["kinds"].get(k)]
        lines += ["", "<b>Odamlar bo'yicha</b>"]
        rows = list(d["people"].items())
        for pid, ks in rows[:15]:
            lines.append(f"👤 {E(d['names'][pid])}: " + " · ".join(f"{ICON[k]} {money(ks[k])}" for k in title if ks.get(k)))
        if len(rows) > 15:
            lines.append(f"… yana {len(rows) - 15} kishi")
    else:
        lines += ["", "Bu oyda yozuv bo'lmagan."]
    if d["closed"]:
        lines += ["", "🎉 Hisobi yopildi: " + ", ".join(E(n) for n in d["closed"][:15])]
    lines += ["━━━━━━━━━━", "<b>Hozir</b>" if ym == cur_m else "<b>Oy oxirida</b>"]
    for mark, t, (was, now_) in (("🟢", "Sizga qarz", d["haq"]), ("🔴", "Siz qarzsiz", d["qarz"])):
        if was or now_:
            lines.append(f"{mark} {t}: <b>{money(now_) or 0}</b>" + ("" if was == now_ else f" (oy boshida {money(was) or 0})"))
    s = st.summary(uid)
    if s["cash"] and ym >= shift(cur_m, -1):
        lines += ([] if ym == cur_m else ["<b>Hozir</b>"]) + [
            "💵 O'zingizda: <b>" + (" + ".join(("−" if v < 0 else "") + fmt(v, c) for c, v in s["cash"].items())) + "</b>",
            f"💰 Asosiy qoldiq: <b>{st.in_total(uid, s['total'], eq=s['both'])}</b>"]
    if ym >= shift(cur_m, -1):                      # kelgusi to'lovlar faqat eng yangi hisobotlarda
        nxt = shift(ym, 1)
        a, b = month_range(nxt)
        rows = st.expected(uid, max(a, today()), b)
        if rows:
            lines += ["", f"📆 <b>{MON[a.month - 1]}da kutilmoqda</b>"] + pay_lines(rows)
        late = st.expected(uid, date(2000, 1, 1), date.fromordinal(today().toordinal() - 1))
        if late:
            lines += ["", "⚠️ <b>Muddati o'tgan</b>"] + pay_lines(late, 6)
    return "\n".join(lines)


# ---------- Excel
HEAD, LINE = PatternFill("solid", fgColor="1D5BD3"), Side(style="thin", color="D5DAE3")
BLUE, RED, GREY = "1D5BD3", "CF3A30", "8790A3"
NUM = {"UZS": "#,##0", "USD": '#,##0.00'}
WHAT = {"lend": "Berdim", "borrow": "Oldim", "repaid": "U qaytardi", "i_repaid": "Men qaytardim"}


def _sheet(wb, title, heads, rows, widths, fmts, total=None, note=None):
    """Bitta jadval varag'i. fmts: {ustun: son formati}; total: oxirgi qator."""
    ws = wb.create_sheet(title)
    top = 1
    if note:
        ws.cell(1, 1, note).font = Font(bold=True, size=13)
        top = 3
    for j, h in enumerate(heads, 1):
        c = ws.cell(top, j, h)
        c.font, c.fill = Font(bold=True, color="FFFFFF"), HEAD
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(j)].width = widths[j - 1]
    ws.row_dimensions[top].height = 32
    for i, r in enumerate(rows + ([total] if total else []), top + 1):
        for j, v in enumerate(r, 1):
            c = ws.cell(i, j)
            c.value = v
            if isinstance(v, str):
                c.data_type = "s"                    # "=" bilan boshlangan izoh formula bo'lib qolmasin
            elif isinstance(v, date):
                c.number_format = "DD.MM.YYYY"
                c.alignment = Alignment(horizontal="center")
            elif v is not None and j in fmts:
                c.number_format = fmts[j]
                if v < 0:
                    c.font = Font(color=RED)
            c.border = Border(bottom=LINE)
            if total and i == top + len(rows) + 1:
                c.font = Font(bold=True)
                c.border = Border(top=Side(style="medium", color=BLUE))
    ws.freeze_panes = ws.cell(top + 1, 1)
    if rows:
        ws.auto_filter.ref = f"A{top}:{get_column_letter(len(heads))}{top + len(rows)}"
    ws.page_setup.orientation, ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = "landscape", 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    return ws


def major(minor, cur):
    return None if not minor else minor / 100 if cur == "USD" else minor


def build_xlsx(st: Store, uid, pid=None):
    """Daftarning Excel nusxasi; pid berilsa faqat shu odam. Qaytaradi: (fayl nomi, baytlar)."""
    ppl = [p for p in st.people(uid) if pid is None or p["id"] == pid]
    names, wb = {p["id"]: p["name"] for p in ppl}, Workbook()
    wb.remove(wb.active)
    who = names[pid] if pid else None
    sched = {p["id"]: st.schedule(uid, p["id"]) for p in ppl}
    ops = [o for o in st.q("SELECT * FROM ops WHERE user_id=? AND deleted IS NULL ORDER BY day, id", uid) if o["person_id"] in names]

    rows, tot = [], {k: 0 for k in ("hu", "hd", "qu", "qd")}
    for p in ppl:
        b = st.bal(uid, p["id"])
        u, d = b.get("UZS", 0), b.get("USD", 0)
        for k, v in (("hu", max(u, 0)), ("hd", max(d, 0)), ("qu", max(-u, 0)), ("qd", max(-d, 0))):
            tot[k] += v
        plan = any(i["rest"] for i in sched[p["id"]])
        state = "Yopiq" if not b else "Muddati o'tgan" if p["due"] and days_left(p["due"]) < 0 else "Bo'lib to'lash" if plan else "Ochiq"
        rows.append([p["name"], major(max(u, 0), "UZS"), major(max(d, 0), "USD"), major(max(-u, 0), "UZS"), major(max(-d, 0), "USD"),
                     date.fromisoformat(p["due"]) if p["due"] and b else None, state, st.count_ops(uid, p["id"])])
    rows.sort(key=lambda r: (r[6] == "Yopiq", r[0].lower()))
    ws = _sheet(wb, "Umumiy", ["Ism", "Sizga qarz, so'm", "Sizga qarz, $", "Siz qarzsiz, so'm", "Siz qarzsiz, $", "Muddat / keyingi to'lov",
                          "Holat", "Yozuvlar"], rows, [26, 18, 14, 18, 14, 17, 17, 11],
           {2: NUM["UZS"], 3: NUM["USD"], 4: NUM["UZS"], 5: NUM["USD"]},
           None if pid else ["JAMI", major(tot["hu"], "UZS"), major(tot["hd"], "USD"), major(tot["qu"], "UZS"), major(tot["qd"], "USD"),
                             None, None, len(ops)],
           f"{who or 'Qarz daftari'} — {dfmt(today())} holati")

    s = st.summary(uid)
    if not pid and s["cash"]:                        # jadval ostida: haq − qarz + o'zidagi pul
        at = ws.max_row + 2
        rows, r = [("", None), ("Haq − qarz", s["net"]), ("O'zimdagi pul", s["cash"]), ("ASOSIY QOLDIQ", s["total"])], st.rate_of(uid)[0]
        if s["both"] and r:                          # hammasi so'mda yoki hammasi dollarda
            rows.append(("Jami, 1$ = " + f"{round(r):,}".replace(",", " "), {c: st.conv(uid, s["total"], c) for c in CURS}))
        for i, (t, d) in enumerate(rows):
            for j, v in enumerate([t, "so'm", "$"] if d is None else [t, major(d.get("UZS", 0), "UZS") or 0, major(d.get("USD", 0), "USD") or 0], 1):
                c = ws.cell(at + i, j, v)
                c.font = Font(bold=i in (0, 3, 4), size=12 if i == 3 else 11, color=RED if isinstance(v, (int, float)) and v < 0 else None)
                if d is not None and j > 1:
                    c.number_format = NUM["UZS"] if j == 2 else NUM["USD"]

    rows, run = [], {}
    for o in ops:
        k = (o["person_id"], o["cur"])
        run[k] = run.get(k, 0) + SIGN[o["kind"]] * o["amount"]
        c = o["cur"]
        rows.append([date.fromisoformat(o["day"]), names[o["person_id"]], WHAT[o["kind"]],
                     major(o["amount"], c) if c == "UZS" else None, major(o["amount"], c) if c == "USD" else None, o["note"],
                     (major(run[k], c) or 0) if c == "UZS" else None, (major(run[k], c) or 0) if c == "USD" else None])
    _sheet(wb, "Yozuvlar", ["Sana", "Ism", "Nima bo'ldi", "Summa, so'm", "Summa, $", "Izoh", "Shundan keyin qoldiq, so'm",
                            "Shundan keyin qoldiq, $"], rows, [12, 24, 16, 17, 13, 34, 20, 17],
           {4: NUM["UZS"], 5: NUM["USD"], 7: NUM["UZS"], 8: NUM["USD"]})

    rows = []
    for p in ppl:
        nums = {}
        for i in sched[p["id"]]:
            n = nums[i["cur"]] = nums.get(i["cur"], 0) + 1
            left = days_left(i["day"])
            state = "To'langan" if not i["rest"] else "Muddati o'tgan" if left < 0 else "Qisman" if i["paid"] else "Kutilmoqda"
            f = (lambda v, c=i["cur"]: (major(v, c) or 0))
            rows.append([p["name"], n, date.fromisoformat(i["day"]), "$" if i["cur"] == "USD" else "so'm", f(i["amount"]), f(i["paid"]),
                         f(i["rest"]), state, "U sizga" if i["dir"] > 0 else "Siz unga"])
    if rows:
        _sheet(wb, "Bo'lib to'lash", ["Ism", "№", "Sana", "Valyuta", "To'lov", "To'landi", "Qoldi", "Holat", "Kim to'laydi"], rows,
               [24, 6, 12, 10, 16, 16, 16, 17, 13], {5: "#,##0.##", 6: "#,##0.##", 7: "#,##0.##"})

    months = {}
    for o in ops:
        m = months.setdefault(o["day"][:7], {})
        k = (o["cur"], SIGN[o["kind"]])
        m[k] = m.get(k, 0) + o["amount"]
    _sheet(wb, "Oylar", ["Oy", "Bergan pulim, so'm", "Olgan pulim, so'm", "Bergan pulim, $", "Olgan pulim, $"],
           [[month_name(m), major(v.get(("UZS", 1)), "UZS"), major(v.get(("UZS", -1)), "UZS"), major(v.get(("USD", 1)), "USD"),
             major(v.get(("USD", -1)), "USD")] for m, v in sorted(months.items(), reverse=True)],
           [18, 20, 20, 17, 17], {2: NUM["UZS"], 3: NUM["UZS"], 4: NUM["USD"], 5: NUM["USD"]})
    buf = io.BytesIO()
    wb.save(buf)
    base = re.sub(r"[^\w-]+", "_", who).strip("_") or "odam" if who else "berdim-oldim"
    return f"{base}_{today().isoformat()}.xlsx", buf.getvalue()
