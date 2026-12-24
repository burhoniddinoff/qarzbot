"""Mini App: API + statik fayllar (aiohttp, bot bilan bitta jarayonda).

Har /api so'rovida X-Init-Data sarlavhasi (Telegram imzosi) tekshiriladi; foydalanuvchi faqat o'z daftarini ko'radi.
Lokal ko'rish uchun: QARZ_DEV=<uid> bo'lsa, X-Dev sarlavhasi bilan imzosiz kirish mumkin (serverda o'rnatilmaydi).
"""
import io
import os
import secrets
import time
from datetime import date
from decimal import Decimal, InvalidOperation

from aiohttp import web

from core import CURS, SIGN, Store, build_plan, days_left, decide, now, per_minor, plan_sign, to_minor, today
from parse import parse

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
MAX_AGE = 2 * 86400


def check_init_data(token, init_data):
    from aiogram.utils.web_app import safe_parse_webapp_init_data
    d = safe_parse_webapp_init_data(token, init_data)
    if time.time() - d.auth_date.timestamp() > MAX_AGE:
        raise ValueError("eskirgan")
    return d.user


def jerr(msg, status=400):
    return web.json_response({"error": msg}, status=status)


@web.middleware
async def auth_mw(request, handler):
    if not request.path.startswith("/api/"):
        return await handler(request)
    st: Store = request.app["st"]
    dev = os.environ.get("QARZ_DEV")
    if dev and request.headers.get("X-Dev"):
        uid = int(dev)
    else:
        try:
            user = check_init_data(request.app["token"], request.headers.get("X-Init-Data", ""))
        except Exception:
            return jerr("Telegram orqali oching", 401)
        uid = user.id
        u = st.user(uid)
        if not u:
            st.upsert_user(uid, user.first_name, user.username)
    u = st.user(uid)
    if not u or not u["allowed"]:
        return jerr("Ruxsat yo'q — botga yozing", 403)
    request["uid"] = uid
    return await handler(request)


def progress(cur_sums: dict, v: int):
    """Qancha qaytgani (0..1): u qarz bo'lsa qaytardi/berdim, siz qarz bo'lsangiz qaytardim/oldim."""
    if v > 0:
        base, back = cur_sums.get("lend", 0), cur_sums.get("repaid", 0)
    elif v < 0:
        base, back = cur_sums.get("borrow", 0), cur_sums.get("i_repaid", 0)
    else:
        return 1.0, 0, 0
    return (min(1.0, back / base) if base else 0.0), back, base


def person_json(st, uid, p, b=None, ks=None):
    b = st.bal(uid, p["id"]) if b is None else b
    ks = ks if ks is not None else st.kind_sums(uid).get(p["id"], {})
    main = max(b, key=lambda c: abs(b[c]) * (12000 if c == "USD" else 100)) if b else None
    prog, back, base = progress(ks.get(main, {}), b.get(main, 0)) if main else (1.0, 0, 0)
    nx = st.next_pay(uid, p["id"]) if b else None
    last = st.one("SELECT MAX(day) d, COUNT(*) n FROM ops WHERE person_id=? AND deleted IS NULL", p["id"])
    return {"id": p["id"], "name": p["name"], "bal": b, "due": p["due"],
            "days": days_left(p["due"]) if p["due"] else None, "main": main, "prog": round(prog, 4),
            "back": back, "base": base, "last": last["d"], "n": last["n"],
            "next": {"day": nx["day"], "rest": nx["rest"], "cur": nx["cur"], "dir": nx["dir"]} if nx else None}


async def home(request):
    st: Store = request.app["st"]
    uid = request["uid"]
    allb, ks = st.all_bal(uid), st.kind_sums(uid)
    ppl = [person_json(st, uid, p, allb.get(p["id"], {}), ks.get(p["id"], {})) for p in st.people(uid)]
    (r, _, own), (mb, rday) = st.rate_of(uid), st.rate("USD")
    s = st.summary(uid)
    return web.json_response({"me": {"id": uid, "name": st.user(uid)["name"]}, "rate": r, "rate_own": own, "rate_mb": mb, "rate_day": rday, "main": st.main_cur(uid),
                              "sum": s, "cash_from": {c: v["day"] for c, v in st.cash(uid).items()}, "people": ppl, "months": st.months(uid), "today": today().isoformat()})


def op_json(o, cash=None):
    c = (cash or {}).get(o["cur"])
    return {"nocash": bool(o["nocash"]), "cash_ok": bool(c and o["id"] > c["after"]), "id": o["id"], "kind": o["kind"], "amount": o["amount"], "cur": o["cur"], "day": o["day"],
            "note": o["note"], "photo": bool(o["photo"]), "created": o["created"]}


async def person(request):
    st: Store = request.app["st"]
    uid, pid = request["uid"], int(request.match_info["pid"])
    p = st.person(uid, pid)
    if not p or p["deleted"]:
        return jerr("Topilmadi", 404)
    ops, cash = st.ops_of(uid, pid, 1000), st.cash(uid)
    sched = [{k: i[k] for k in ("id", "day", "amount", "paid", "rest", "cur", "dir")} | {"days": days_left(i["day"])}
             for i in st.schedule(uid, pid)]
    return web.json_response({"p": person_json(st, uid, p), "ops": [op_json(o, cash) for o in ops],
                              "sched": sched if any(i["rest"] for i in sched) else []})


def _amount(v, cur):
    try:
        a = Decimal(str(v).replace(" ", "").replace(",", "."))
    except InvalidOperation:
        return None
    return to_minor(a, cur) if a > 0 else None


def _day(v, default=None):
    if not v:
        return default
    try:
        return date.fromisoformat(v)
    except ValueError:
        return False


def _spec(j):
    """Mini App yuborgan bo'lish sharti: {n, first?, per?}. Xato bo'lsa None."""
    try:
        n = int(j.get("n") or 0) or None
    except (TypeError, ValueError):
        return None
    first = _day(j.get("first"))
    per = None
    if j.get("per"):
        try:
            per = Decimal(str(j["per"]).replace(" ", "").replace(",", "."))
        except InvalidOperation:
            return None
    if first is False or (n is None and not per):
        return None
    return {"n": n, "first": first, "per": per}


async def plan_preview(request):
    """Saqlashdan oldin jadvalni ko'rsatish: {amount, cur, plan:{n, first}, day}."""
    j = await request.json()
    cur = j.get("cur") if j.get("cur") in CURS else "UZS"
    minor, spec = _amount(j.get("amount"), cur), _spec(j.get("plan") or {})
    items = build_plan(minor, cur, spec, _day(j.get("day"), today()) or today()) if minor and spec else None
    return web.json_response({"items": [{"day": d.isoformat(), "amount": a} for d, a in items or []]})


async def person_plan(request):
    """Odamning hozirgi qoldig'ini bo'lib to'lashga o'tkazish yoki jadvalni olib tashlash ({off: true})."""
    st: Store = request.app["st"]
    uid, pid = request["uid"], int(request.match_info["pid"])
    p = st.person(uid, pid)
    if not p or p["deleted"]:
        return jerr("Topilmadi", 404)
    j = await request.json()
    if j.get("off"):
        st.drop_plan(uid, pid)
        return web.json_response({"ok": True})
    cur, spec = j.get("cur"), _spec(j)
    if cur not in CURS or not spec:
        return jerr("Necha oyga bo'lishni tanlang")
    if not st.make_plan(uid, pid, cur, spec):
        return jerr("Bunday bo'lib bo'lmadi: 2 dan 60 tagacha to'lov bo'lsin")
    return web.json_response({"ok": True})


async def move_item(request):
    st: Store = request.app["st"]
    uid, iid = request["uid"], int(request.match_info["iid"])
    if not st.item(uid, iid):
        return jerr("Topilmadi", 404)
    j = await request.json()
    d = _day(j.get("day"))
    if not d:
        return jerr("Sana noto'g'ri")
    st.move_item(uid, iid, d, following=bool(j.get("all")))
    return web.json_response({"ok": True})


async def rate_post(request):
    """{rate: son | null (Markaziy bank)} — o'z kursi; {cur: UZS|USD} — qoldiq qaysi valyutada ko'rinadi."""
    st: Store = request.app["st"]
    uid, j = request["uid"], await request.json()
    if j.get("cur") in CURS:
        st.set_main_cur(uid, j["cur"])
    if "rate" in j:
        try:
            v = None if j["rate"] is None else float(j["rate"])
        except (TypeError, ValueError):
            return jerr("Kursni yozing")
        if not st.set_own_rate(uid, v):
            near = st.rate_near(v)
            return jerr("Bu kursga o'xshamaydi" + (", " + f"{round(near):,}".replace(",", " ") + " emasmi?" if near else ""))
    return web.json_response({"ok": True})


async def cash_get(request):
    c = request.app["st"].cash(request["uid"])
    return web.json_response({"cash": {k: {"amount": v["amount"], "day": v["day"], "moves": [
        {"ts": m[0], "amount": m[1], "name": m[2]} for m in v["moves"][-8:]][::-1]} for k, v in c.items()}})


async def cash_post(request):
    """O'zidagi pul: {act: set|in|out, cur, amount, note} · {act: off} · {act: undo, ids}."""
    st: Store = request.app["st"]
    uid, j = request["uid"], await request.json()
    act, cur = j.get("act"), j.get("cur")
    if act == "undo":
        for i in (j.get("ids") or [])[:4]:
            st.cash_undo(uid, int(i))
        return web.json_response({"ok": True})
    if act == "off":
        return web.json_response({"ok": True, "ids": [st.cash_add(uid, "off", c, 0) for c in st.cash(uid)]})
    if act not in ("set", "in", "out") or cur not in CURS:
        return jerr("Noto'g'ri so'rov")
    zero = act == "set" and str(j.get("amount", "")).strip() in ("0", "0.00")
    minor = 0 if zero else _amount(j.get("amount"), cur)
    if minor is None:
        return jerr("Summani yozing")
    return web.json_response({"ok": True, "ids": [st.cash_add(uid, act, cur, minor, (j.get("note") or "").strip()[:100] or None)]})


async def excel(request):
    """Excel faylni bot chatiga yuboradi (Telegram ichida fayl yuklab olish har telefonda ishlamaydi)."""
    st: Store = request.app["st"]
    uid, bot = request["uid"], request.app.get("bot")
    pid = (await request.json()).get("pid")
    if pid and not st.person(uid, int(pid)):
        return jerr("Topilmadi", 404)
    if not bot:
        return jerr("Bot ulanmagan")
    from aiogram.types import BufferedInputFile
    from report import build_xlsx
    name, data = build_xlsx(st, uid, int(pid) if pid else None)
    await bot.send_document(uid, BufferedInputFile(data, name), caption="📄 Mini ilovadan so'ralgan Excel")
    return web.json_response({"ok": True})


async def parse_text(request):
    st: Store = request.app["st"]
    uid = request["uid"]
    text = ((await request.json()).get("text") or "").strip()[:300]
    e = parse(text, today())
    mt = st.match(uid, e.tokens)
    res = {"amount": str(e.amount) if e.amount is not None else None, "cur": e.cur, "unsure": e.unsure_amount,
           "due": e.due.isoformat() if e.due else None, "day": e.opdate.isoformat() if e.opdate else None,
           "pid": None, "name": None, "cands": [], "kind": None, "remain": e.action == "remain"}
    if mt["st"] == "one":
        res["pid"], res["name"] = mt["p"]["id"], mt["p"]["name"]
    elif mt["st"] in ("many", "fuzzy"):
        res["cands"] = [{"id": p["id"], "name": p["name"]} for p in mt["ps"]]
        res["name"] = mt.get("new") or (e.tokens[0] if e.tokens else None)
    elif mt["st"] == "new":
        res["name"] = mt["new"]
    res["note"] = " ".join(e.tokens[mt["n"]:]) or None
    cur = e.cur or "UZS"
    bal = st.bal(uid, res["pid"]).get(cur, 0) if res["pid"] else 0
    if not res["remain"]:
        res["kind"] = decide(e.action, plan_sign(e), mt.get("hint"), bal)
    if e.plan and e.amount and not e.unsure_amount:
        items = build_plan(to_minor(e.amount, cur), cur, e.plan, e.opdate or today())
        per = per_minor(e.plan, cur)
        res["plan"] = {"n": len(items) if items else None, "first": items[0][0].isoformat() if items else None,
                       "per": str(Decimal(per) / (100 if cur == "USD" else 1)) if items and per else None}
    return web.json_response(res)


async def add_op(request):
    st: Store = request.app["st"]
    uid = request["uid"]
    j = await request.json()
    kind, cur = j.get("kind"), j.get("cur") or "UZS"
    if kind not in SIGN or cur not in CURS:
        return jerr("Turi yoki valyuta noto'g'ri")
    minor = _amount(j.get("amount"), cur)
    if not minor:
        return jerr("Summani yozing")
    day, due = _day(j.get("day"), today()), _day(j.get("due"))
    if day is False or due is False:
        return jerr("Sana noto'g'ri")
    plan = None
    if j.get("plan") and kind in ("lend", "borrow"):
        spec = _spec(j["plan"])
        plan = build_plan(minor, cur, spec, day) if spec else None
        if not plan:
            return jerr("Bo'lib to'lash: 2 dan 60 tagacha to'lov bo'lsin")
        due = None
    pid, fresh = j.get("pid"), 0
    if pid:
        p = st.person(uid, int(pid))
        if not p or p["deleted"]:
            return jerr("Odam topilmadi")
        pid = p["id"]
    else:
        name = (j.get("name") or "").strip()[:64]
        if not name:
            return jerr("Ismni yozing")
        same = [p for p in st.people(uid) if p["name"].lower() == name.lower()]
        pid, fresh = (same[0]["id"], 0) if same else (st.add_person(uid, name), 1)
    note = (j.get("note") or "").strip()[:200] or None
    oid = st.add_op(uid, pid, kind, minor, cur, day, due or None, note, src="miniapp", new_person=fresh,
                    nocash=bool(j.get("nocash")))
    if plan:
        st.add_plan(uid, pid, cur, SIGN[kind], plan, op_id=oid, per=per_minor(spec, cur))
    return web.json_response({"ok": True, "pid": pid, "oid": oid})


async def edit_op(request):
    st: Store = request.app["st"]
    uid, oid = request["uid"], int(request.match_info["oid"])
    o = st.op(uid, oid)
    if not o:
        return jerr("Topilmadi", 404)
    j = await request.json()
    f = {}
    if "kind" in j:
        if j["kind"] not in SIGN:
            return jerr("Turi noto'g'ri")
        f["kind"] = j["kind"]
    cur = j.get("cur", o["cur"])
    if cur not in CURS:
        return jerr("Valyuta noto'g'ri")
    if cur != o["cur"]:
        f["cur"] = cur
    if "amount" in j:
        m = _amount(j["amount"], cur)
        if not m:
            return jerr("Summani yozing")
        f["amount"] = m
    if "day" in j:
        d = _day(j["day"])
        if not d:
            return jerr("Sana noto'g'ri")
        f["day"] = d.isoformat()
    if "note" in j:
        f["note"] = (j["note"] or "").strip()[:200] or None
    if "nocash" in j:
        f["nocash"] = int(bool(j["nocash"]))
    if f:
        st.edit_op(uid, oid, **f)
    return web.json_response({"ok": True, "pid": o["person_id"]})


async def del_op(request):
    st: Store = request.app["st"]
    uid, oid = request["uid"], int(request.match_info["oid"])
    o = st.undo(uid, oid, redo=request.match_info["act"] == "restore")
    if not o:
        return jerr("Topilmadi", 404)
    p = st.person(uid, o["person_id"])
    return web.json_response({"ok": True, "pid": o["person_id"], "person_gone": bool(p["deleted"])})


async def edit_person(request):
    st: Store = request.app["st"]
    uid, pid = request["uid"], int(request.match_info["pid"])
    p = st.person(uid, pid)
    if not p:
        return jerr("Topilmadi", 404)
    j = await request.json()
    if "name" in j:
        name = (j["name"] or "").strip()[:64]
        if not name:
            return jerr("Ism bo'sh")
        if any(q["name"].lower() == name.lower() and q["id"] != pid for q in st.people(uid)):
            return jerr("Bu ism band")
        st.rename(uid, pid, name)
    if "due" in j:
        d = _day(j["due"])
        if d is False:
            return jerr("Sana noto'g'ri")
        if st.next_pay(uid, pid):
            return jerr("Bu qarz bo'lib to'lanadi — sanani jadvaldan o'zgartiring")
        st.set_due(uid, pid, d)
    return web.json_response({"ok": True})


async def person_action(request):
    st: Store = request.app["st"]
    uid, pid, act = request["uid"], int(request.match_info["pid"]), request.match_info["act"]
    p = st.person(uid, pid)
    if not p:
        return jerr("Topilmadi", 404)
    if act == "settle":
        grp = "s" + secrets.token_hex(3)
        for cur, v in st.bal(uid, pid).items():
            st.add_op(uid, pid, "repaid" if v > 0 else "i_repaid", abs(v), cur, note="to'liq yopildi", src="miniapp",
                      grp=grp)
        return web.json_response({"ok": True, "grp": grp, "due": p["due"]})
    if act == "unsettle":
        j = await request.json()
        st.undo_grp(uid, j.get("grp", "-"))
        d = _day(j.get("due"))
        if d and st.bal(uid, pid) and not st.next_pay(uid, pid):          # yopilganda o'chgan muddat qaytadi
            st.set_due(uid, pid, d)
        return web.json_response({"ok": True})
    if act in ("delete", "restore"):
        st.delete_person(uid, pid, restore=act == "restore")
        return web.json_response({"ok": True})
    return jerr("Noma'lum amal")


async def photo(request):
    st: Store = request.app["st"]
    uid, oid = request["uid"], int(request.match_info["oid"])
    o = st.op(uid, oid)
    bot = request.app.get("bot")
    if not o or not o["photo"] or not bot:
        return jerr("Rasm yo'q", 404)
    cache = os.path.join(request.app["cache"], f"{oid}.jpg")
    if not os.path.exists(cache):
        f = await bot.get_file(o["photo"])
        buf = io.BytesIO()
        await bot.download_file(f.file_path, buf)
        os.makedirs(request.app["cache"], exist_ok=True)
        with open(cache, "wb") as fh:
            fh.write(buf.getvalue())
    return web.FileResponse(cache, headers={"Cache-Control": "private, max-age=86400"})


async def index(request):
    """index.html: css/js havolasiga fayl o'zgargan vaqtni qo'yamiz — Telegram eski nusxani keshdan bermasin."""
    v = int(max(os.path.getmtime(os.path.join(STATIC, f)) for f in ("app.js", "app.css")))
    with open(os.path.join(STATIC, "index.html"), encoding="utf-8") as fh:
        html = fh.read().replace("__V__", str(v))
    return web.Response(text=html, content_type="text/html", headers={"Cache-Control": "no-cache"})


def make_app(st: Store, token: str, bot=None, cache_dir=None):
    app = web.Application(middlewares=[auth_mw], client_max_size=64 * 1024)
    app["st"], app["token"], app["bot"] = st, token, bot
    app["cache"] = cache_dir or os.path.join(os.path.dirname(STATIC), "cache")
    app.router.add_get("/", index)
    app.router.add_get("/api/home", home)
    app.router.add_get("/api/person/{pid:\\d+}", person)
    app.router.add_post("/api/parse", parse_text)
    app.router.add_post("/api/plan_preview", plan_preview)
    app.router.add_post("/api/person/{pid:\\d+}/plan", person_plan)
    app.router.add_post("/api/item/{iid:\\d+}", move_item)
    app.router.add_post("/api/excel", excel)
    app.router.add_get("/api/cash", cash_get)
    app.router.add_post("/api/rate", rate_post)
    app.router.add_post("/api/cash", cash_post)
    app.router.add_post("/api/op", add_op)
    app.router.add_post("/api/op/{oid:\\d+}", edit_op)
    app.router.add_post("/api/op/{oid:\\d+}/{act:del|restore}", del_op)
    app.router.add_post("/api/person/{pid:\\d+}", edit_person)
    app.router.add_post("/api/person/{pid:\\d+}/{act:settle|unsettle|delete|restore}", person_action)
    app.router.add_get("/api/photo/{oid:\\d+}", photo)
    app.router.add_static("/static/", STATIC, append_version=True)
    return app


async def start_web(st, token, bot, host="127.0.0.1", port=8066):
    runner = web.AppRunner(make_app(st, token, bot))
    await runner.setup()
    await web.TCPSite(runner, host, port).start()
    return runner
