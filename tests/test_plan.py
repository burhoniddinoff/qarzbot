"""Bo'lib to'lash, oylik hisobot va Excel: matn -> jadval -> to'lov -> eslatma. Ishga tushirish: python tests/test_plan.py"""
import asyncio
import io
import random
from datetime import date

from harness import B, CLOCK, OTHER, OWNER, Client, N, ok, set_day  # noqa: F401
from openpyxl import load_workbook

import core
import report
from core import SIGN, Store, build_plan, split_amount
from parse import parse, parse_plan_only

T = date(2026, 12, 24)


def test_parse():
    def pl(x):
        e = parse(x, T)
        return e, e.plan or {}
    for x, want in [
        ("Ali 1000$ berdim 6 oyga bo'lib", {"n": 6}), ("Ali 1000$ berdim 6 oyga bolib tolashga", {"n": 6}),
        ("Ali 1000$ berdim olti oyga bo'lib har oyning 25-sanasida", {"n": 6, "day": 25}),
        ("Ali 1000$ berdim 6 oyga bo'lib har oy 5 da", {"n": 6, "day": 5, "per": None}),
        ("Ali 1000$ berdim oyiga 200$ dan", {"per": 200, "per_cur": "USD", "n": None}),
        ("Ali 1000$ berdim 6 oyga bo'lib har oy 24 da 167$ dan", {"n": 6, "day": 24, "per": 167}),
        ("Ali 1000$ berdim 24.06.2027 gacha 6 oyga bo'lib", {"n": 6, "last": date(2027, 6, 24)}),
        ("Ali 1000$ berdim 6 oyga bo'lib 25.01 dan boshlab", {"n": 6, "first": date(2027, 1, 25)}),
        ("Ali 1000$ berdim bir yilga bo'lib", {"n": 12}), ("Ali 5 mln berdim 10 haftaga bo'lib", {"n": 10, "unit": "hafta"}),
    ]:
        e, p = pl(x)
        ok(all(p.get(k) == v for k, v in want.items()) and e.tokens == ["Ali"] and e.amount in (1000, 5000000) and not e.due, x)
    for x in ("Ali 1000$ qarz bo'lib qoldi", "Ali 200$ bo'lib to'ladi", "Ali 500k berdim 20.12 gacha", "Ali har oy 200$ beradi", "Ali 1000$ berdim 6 oyga"):
        ok(pl(x)[1] == {}, "jadval emas: " + x)
    ok(parse("Ali 1000$ berdim 6 oyga", T).due == date(2027, 6, 24), "oddiy muddat buzilmagan")
    ok(parse_plan_only("6", T)["n"] == 6 and parse_plan_only("oyiga 200$ dan", T)["per"] == 200 and not parse_plan_only("salom", T), "faqat shart")


def test_split():
    rnd = random.Random(1)
    for _ in range(3000):
        cur, n = rnd.choice(["UZS", "USD"]), rnd.randint(2, 60)
        tot = rnd.randint(n, 10 ** rnd.randint(3, 9))
        per = rnd.choice([None, None, rnd.randint(1, tot)])
        if per and tot / per > 60:
            per = None
        r = split_amount(tot, n, cur, per)
        assert sum(r) == tot and min(r) > 0 and len(r) <= n, (tot, n, cur, per, r)
    ok(split_amount(100000, 6, "USD") == [16700] * 5 + [16500], "1000$ / 6")
    ok([d.isoformat() for d, _ in build_plan(300000, "USD", {"n": 3, "day": 31}, T)] == ["2027-01-31", "2027-02-28", "2027-03-31"], "oy oxiri, birinchisi 10 kundan yaqin emas")


def test_random_ledger():
    """Tasodifiy yozuvlar: jadval qoldig'i hech qachon umumiy qoldiqdan oshmaydi, bekor/qaytarish holatni aynan tiklaydi."""
    for seed in range(150):
        rnd, st = random.Random(seed), Store(":memory:")
        st.upsert_user(1, "x", None, allowed=1)
        pid, oids = st.add_person(1, "Ali"), []
        for _ in range(rnd.randint(3, 14)):
            act = rnd.random()
            bal = st.bal(1, pid).get("USD", 0)
            if act < .35:
                amt = rnd.randint(20, 2000) * 100
                oid = st.add_op(1, pid, rnd.choice(["lend", "lend", "borrow"]), amt, "USD")
                if rnd.random() < .7:
                    st.add_plan(1, pid, "USD", SIGN[st.op(1, oid)["kind"]], build_plan(amt, "USD", {"n": rnd.randint(2, 12)}, T), op_id=oid)
                oids.append(oid)
            elif act < .7 and bal:
                oids.append(st.add_op(1, pid, "repaid" if bal > 0 else "i_repaid", rnd.randint(1, abs(bal)), "USD"))
            elif act < .8 and oids:
                st.undo(1, rnd.choice(oids))
            elif act < .9 and oids:
                st.edit_op(1, rnd.choice(oids), amount=rnd.randint(100, 300000))
            elif bal:
                st.make_plan(1, pid, "USD", {"n": rnd.randint(2, 9)})
            s = st.schedule(1, pid)
            bal = st.bal(1, pid).get("USD", 0)
            for sign in (1, -1):
                assert sum(i["rest"] for i in s if i["dir"] == sign) <= max(0, sign * bal), seed
            assert all(0 <= i["paid"] <= i["amount"] for i in s), seed
            p, nx = st.person(1, pid), st.next_pay(1, pid)
            assert (p["due"] == nx["day"] and p["plan_due"]) if nx else not p["plan_due"], seed
        if oids:
            live = [o for o in oids if not st.op(1, o)["deleted"]]
            if live:
                a, o = [(i["id"], i["paid"]) for i in st.schedule(1, pid)], rnd.choice(live)
                st.undo(1, o)
                st.undo(1, o, redo=True)
                assert a == [(i["id"], i["paid"]) for i in st.schedule(1, pid)], seed
    N["ok"] += 1


def test_move():
    def run(spec, n_move, day, following=True):
        st = Store(":memory:")
        st.upsert_user(1, "x", None, allowed=1)
        pid = st.add_person(1, "Ali")
        oid = st.add_op(1, pid, "lend", 60000, "USD", T)
        st.add_plan(1, pid, "USD", 1, build_plan(60000, "USD", spec, T), op_id=oid)
        st.move_item(1, st.schedule(1, pid)[n_move]["id"], day, following)
        return [i["day"][5:] for i in st.schedule(1, pid)]
    ok(run({"n": 4}, 0, date(2027, 1, 31)) == ["01-31", "02-28", "03-31", "04-30"], "har oy bir xil kunda qoladi")
    ok(run({"n": 4}, 1, date(2027, 3, 24)) == ["01-24", "03-24", "04-24", "05-24"], "o'rtadan 1 oyga")
    ok(run({"n": 3, "unit": "hafta"}, 0, date(2027, 1, 2)) == ["01-02", "01-09", "01-16"], "haftalik")
    ok(run({"n": 3}, 0, date(2027, 2, 1), False) == ["02-01", "02-24", "03-24"], "faqat bittasi")


async def test_bot():
    c, st = Client(), B.st
    t = await c.say("Ali 1000$ berdim 6 oyga bo'lib")
    ok("Bo'lib to'lash</b> — 6 ta" in t and "1. 24.01.2027 — $167" in t and "6. 24.06.2027 — $165" in t, "matndan jadval")
    ok(any(d.get("reply_markup") is B.MENU or "yangilik" in (d.get("text") or "") for _, d in c.s.out), "yangi menyu bir marta")
    pid = st.people(OWNER)[0]["id"]
    ok(st.person(OWNER, pid)["due"] == "2027-01-24", "muddat = keyingi to'lov")
    await c.press("Bekor")
    ok(not st.people(OWNER) and "yangilik" not in str(c.s.out), "bekor qilindi")
    await c.press("Qaytarish")
    ok(st.next_pay(OWNER, pid)["rest"] == 16700, "qaytarildi")

    t = await c.say("Ali 100$ qaytardi")
    ok("24.01.2027 — $67" in t and "jami $167 dan" in t, "qisman to'lov")
    t = await c.say("Ali")
    ok("0 / 6 to'lov yopilgan" in t and "Keyingi to'lov" in t, "karta")
    t = await c.press("To'ladi: $67")
    ok("24.02.2027 — $167" in t and st.bal(OWNER, pid)["USD"] == 83300, "bir bosishda to'lov")
    old = [b.callback_data for r in c.kb for b in r]
    first = st.schedule(OWNER, pid)[0]["id"]
    t = await c.cb(f"ip:{first}")
    ok("allaqachon yopilgan" in t and st.bal(OWNER, pid)["USD"] == 83300, "ikki marta bosilsa ham bitta yozuv")
    ok(old, "tugmalar bor")

    await c.press("Boshqa summa")
    t = await c.say("150")
    ok(st.bal(OWNER, pid)["USD"] == 68300 and "24.02.2027 — $17" in t, "boshqa summa: 150 = $150")
    await c.cb(f"v:{pid}")
    await c.press("Boshqa summa")
    t = await c.say("Vali 300k berdim")
    ok(any(p["name"] == "Vali" for p in st.people(OWNER)) and st.bal(OWNER, pid)["USD"] == 68300, "savol paytida oddiy yozuv ham o'tadi")

    await c.cb(f"v:{pid}")
    await c.press("Sanani surish")
    t = await c.press("+1 hafta")
    ok("03.03.2027 — $167 (qoldi $17)" in t, "bitta to'lov surildi")
    await c.press("Sanani surish")
    t = await c.press("Hammasini 1 oyga")
    ok("03.04.2027" in t and "24.07.2027" in t and "24.01.2027" in t, "hammasi surildi, yopilgani joyida")
    t = await c.cb(f"dn:{pid}")
    ok(st.person(OWNER, pid)["due"] == "2027-04-03", "eski «muddat» tugmasi jadvalni buzmaydi")

    await c.press("Qayta bo'lish")
    t = await c.press("10 oy")
    ok("10 ta to'lov" in t and "$68" in t and "1. 03.04.2027" in t, "qayta bo'lish qoldiqdan, kuni saqlanadi")
    await c.press("Qayta bo'lish")
    await c.press("O'zim yozaman")
    t = await c.say("oyiga 200$ dan har oy 10 da")
    ok("4 ta to'lov" in t and "10.01.2027 — $200" in t and "— $83" in t, "o'zi yozgan shart")
    await c.press("Jadvalsiz")
    t = await c.press("Ha, olib")
    ok(st.person(OWNER, pid)["due"] == "2027-04-10" and not st.next_pay(OWNER, pid) and "Muddat: 10.04.2027" in t, "jadvalsiz: oxirgi sana qoldi")
    await c.press("Bo'lib to'lash")
    t = await c.press("oxirgisi 10.04.2027")
    ok("10.01.2027" in t and "10.04.2027" in t, "bor muddatga qarab bo'lish")

    # jadval ustiga yangi muddatli qarz: ikkalasi bitta ro'yxatda
    t = await c.say("Ali 50$ berdim 15.01 gacha")
    ok([i["day"] for i in st.schedule(OWNER, pid)][:2] == ["2027-01-10", "2027-01-15"], "qo'shimcha muddat jadvalga qo'shildi")
    # men qarzman
    t = await c.say("Karim akadan 3 mln oldim 3 oyga bo'lib har oy 5 da")
    ok("Siz Karim akaga <b>3 000 000 so'm" in t and "05.01.2027 — 1 000 000" in t, "o'zim olgan qarz")
    t = await c.say("Karim aka")
    t = await c.press("To'ladim: 1 000 000")
    ok("05.02.2027" in t, "men to'ladim")
    # eski qarz ustiga yangisi: men qarz bo'lsam ham "berdim ... bo'lib" yangi qarz
    t = await c.say("Zafar 1200$ berdim bo'lib to'laydi")
    ok("necha oyga" in t, "oy soni so'raladi")
    t = await c.press("12 oy")
    ok("12 ta to'lov" in t and "$100" in t, "tugma bilan 12 oy")
    # ko'p qatorli
    t = await c.say("Soli 600$ berdim 3 oyga bo'lib\nBoli 200k berdim")
    ok("3 ta to'lovga" in t, "import ko'rinishi")
    await c.press("tasini yozish")
    soli = next(p for p in st.people(OWNER) if p["name"] == "Soli")
    ok(len(st.schedule(OWNER, soli["id"])) == 3, "importda jadval")
    # tahrir: summa o'zgarsa qayta bo'linadi
    oid = st.ops_of(OWNER, soli["id"])[0]["id"]
    st.edit_op(OWNER, oid, amount=90000)
    ok([i["amount"] for i in st.schedule(OWNER, soli["id"])] == [30000] * 3, "tahrirda qayta bo'lindi")
    await c.say("Soli")
    await c.press("Hisobni yopish")
    await c.press("Ha, yopilsin")
    ok(st.person(OWNER, soli["id"])["due"] is None, "yopilganda muddat yo'q")
    await c.press("Bekor")
    ok(st.person(OWNER, soli["id"])["due"] == "2027-01-24", "yopish bekor — jadval qaytdi")
    t = await c.say("⏰ Muddatlar")
    ok("30 kun ichida" in t and "🔴 <b>Karim aka" in t, "muddatlar")


async def test_reminders():
    c, st = Client(), B.st
    st.x("DELETE FROM ops"), st.x("DELETE FROM people"), st.x("DELETE FROM plans"), st.x("DELETE FROM plan_items")
    set_day(2026, 12, 24)
    await c.say("Ali 600$ berdim 3 oyga bo'lib")
    pid = st.people(OWNER)[0]["id"]
    got = {}
    d = date(2026, 12, 25)
    while d < date(2027, 3, 20):
        set_day(d.year, d.month, d.day)
        c.s.out.clear()
        await B.run_reminders(c.bot)
        await B.run_reminders(c.bot)                    # bir kunda ikkinchi marta — takror yo'q
        if c.s.out:
            ok(len(c.s.out) == 1, "kuniga bitta")
            got[d.isoformat()] = c.last()
        if d == date(2027, 2, 2):
            await c.press("To'ladi: $200")
        d = date.fromordinal(d.toordinal() + 1)
    ok(list(got)[:5] == ["2027-01-21", "2027-01-24", "2027-01-25", "2027-01-31", "2027-02-21"], f"eslatma kunlari {list(got)}")
    ok("3 kun qoldi" in got["2027-01-21"] and "bugun" in got["2027-01-24"] and "1 kun kechikdi" in got["2027-01-25"], "matnlari")
    ok("2-to'lov" in got["2027-02-24"] and "1-to'lov" not in got["2027-02-24"], "to'langani eslatilmaydi")
    set_day(2027, 3, 24)
    c.s.out.clear()
    await B.run_reminders(c.bot)
    t = c.last()
    ok("bugun" in t and "2-to'lov" in t and "3-to'lov" in t, "kechikkani ham ko'rinadi")
    await c.press("hammasini (2 ta): $400")
    ok(not st.bal(OWNER, pid), "ikkalasi birdan yopildi")


async def test_report():
    c, st = Client(), B.st
    st.x("DELETE FROM ops"), st.x("DELETE FROM people"), st.x("DELETE FROM plans"), st.x("DELETE FROM plan_items")
    set_day(2026, 12, 24)
    for x in ("01.11 Vali 2 mln berdim", "05.12 Vali 2 mln qaytardi", "Ali 1000$ berdim 6 oyga bo'lib", "Karimdan 3 mln oldim 10.01 gacha"):
        await c.say(x)
    st.add_op(OWNER, st.people(OWNER)[0]["id"], "lend", 100, "UZS", note='=HYPERLINK("x")')
    t = await c.say("🗓 Hisobot")
    ok("Dekabr 2026" in t and "Berganingiz: <b>100 so'm + $1 000" in t and "Yopildi" not in t and "Hisobi yopildi: Vali" in t, "hisobot")
    ok("Yanvarda kutilmoqda" in t and "24.01 Ali — $167" in t and "🔴 10.01 Karim — 3 000 000" in t, "kelasi oy")
    t = await c.press("Noyabr 2026")
    ok("Noyabr 2026" in t and "Oy oxirida" in t and "2 000 000" in t and "kutilmoqda" not in t, "oldingi oy")
    set_day(2027, 1, 1)
    c.s.out.clear()
    await B.run_month_report(c.bot, "2026-12")
    ok(len(c.s.out) == 1 and "Dekabr 2026" in c.last(), "1-yanvarda o'tgan oy hisoboti, faqat daftari borga")
    set_day(2026, 12, 24)
    t = await c.say("/excel")
    ok(c.s.out[0][0] == "SendDocument" and "Qarz daftaringiz" in t, "Excel yuborildi")
    name, data = report.build_xlsx(st, OWNER)
    wb = load_workbook(io.BytesIO(data))
    ok(wb.sheetnames == ["Umumiy", "Yozuvlar", "Bo'lib to'lash", "Oylar"], "varaqlar")
    ws = wb["Umumiy"]
    tot = [r for r in ws.iter_rows(values_only=True) if r[0] == "JAMI"][0]
    ok(tot[1:5] == (100, 1000, 3000000, None), f"jami {tot}")
    ok(any(r[5] == '=HYPERLINK("x")' for r in wb["Yozuvlar"].iter_rows(values_only=True))
       and all(x.data_type != "f" for r in wb["Yozuvlar"].iter_rows() for x in r), "izoh formula bo'lmaydi")
    ok(sum(r[4] for r in wb["Bo'lib to'lash"].iter_rows(min_row=2, values_only=True)) == 1000, "jadval jami")
    pid = next(p["id"] for p in st.people(OWNER) if p["name"] == "Ali")
    name, data = report.build_xlsx(st, OWNER, pid)
    ok(name.startswith("Ali_") and "Vali" not in str([r for r in load_workbook(io.BytesIO(data))["Yozuvlar"].iter_rows(values_only=True)]), "bitta odam")
    # begona odam boshqaning jadvaliga tega olmaydi
    st.upsert_user(OTHER, "Boshqa", None, allowed=1)
    o = Client(OTHER, "Boshqa")
    iid, before = st.next_pay(OWNER, pid)["id"], st.bal(OWNER, pid)
    t = await o.cb(f"ip:{iid}")
    ok("topilmadi" in t and st.bal(OWNER, pid) == before, "begona tugma")
    for bad in (f"im:{iid}", f"ia:{iid}"):
        await o.cb(bad)
    ok(st.next_pay(OWNER, pid)["day"] == "2027-01-24", "begona sura olmaydi")


if __name__ == "__main__":
    test_parse(), test_split(), test_move(), test_random_ledger()
    for f in (test_bot, test_reminders, test_report):
        asyncio.run(f())
    print("hammasi o'tdi:", N["ok"])
