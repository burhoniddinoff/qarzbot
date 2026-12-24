"""O'zidagi pul va asosiy qoldiq. Ishga tushirish: python tests/test_cash.py"""
import asyncio
import io
import random

from harness import B, OTHER, OWNER, Client, N, ok, set_day
from openpyxl import load_workbook

import report
from core import SIGN, Store
from parse import parse_cash, parse_own, parse_rate


def test_parse():
    f = lambda x, force=None: (lambda r: r and (r[0], [(float(a), c) for a, c, _ in r[1]], r[2]))(parse_cash(x, force))  # noqa: E731
    for x, w in [("naqd 500$", ("set", [(500, "USD")], None)), ("menda 500$ bor", ("set", [(500, "USD")], None)),
                 ("hozir cho'ntagimda 500$ pulim bor", ("set", [(500, "USD")], None)),
                 ("Naqd 500$ va 2 mln", ("set", [(500, "USD"), (2e6, None)], None)),
                 ("naqd +200$ Oylik", ("in", [(200, "USD")], "Oylik")), ("chiqim 50k bozor", ("out", [(50000, None)], "bozor"))]:
        ok(f(x) == w, x)
    for x in ("menda Alining 500$ bor", "Ali 500k naqd berdim", "Ali 500k berdim", "Vali 200$ qaytardi kartamga", "naqd", "kirim"):
        ok(f(x) is None, "naqd emas: " + x)


def test_random():
    """Qarz berish/qaytarish asosiy qoldiqni o'zgartirmaydi; bekor qilish aynan qaytaradi."""
    for seed in range(200):
        rnd, st = random.Random(seed), Store(":memory:")
        st.upsert_user(1, "x", None, allowed=1)
        pids = [st.add_person(1, n) for n in ("Ali", "Vali")]
        for _ in range(4):
            st.add_op(1, rnd.choice(pids), rnd.choice(list(SIGN)), rnd.randint(1, 9999), "USD")
        st.cash_add(1, "set", "USD", 50000)
        total, live = st.summary(1)["total"]["USD"], []
        for _ in range(12):
            r = rnd.random()
            if r < .6 or not live:
                live.append(st.add_op(1, rnd.choice(pids), rnd.choice(list(SIGN)), rnd.randint(1, 9999), "USD"))
            elif r < .8:
                st.undo(1, live.pop(rnd.randrange(len(live))))
            else:
                st.edit_op(1, rnd.choice(live), amount=rnd.randint(1, 9999), kind=rnd.choice(list(SIGN)))
            assert st.summary(1)["total"]["USD"] == total, seed
        st.cash_add(1, "in", "USD", 700)
        assert st.summary(1)["total"]["USD"] == total + 700, seed
        assert "UZS" not in st.cash(1)
    N["ok"] += 1


def test_own():
    """Tabiiy gaplar: o'zidagi pul (kursi bilan) qarz yozuvidan ajraladi."""
    f = lambda x: (lambda r: r and ([(float(a), c) for a, c, _ in r[0][1]], r[1]))(parse_own(x))  # noqa: E731
    for x, w in [("Ozimdagi pul 12 000 000 so'm kurs 1200 dan", ([(12e6, "UZS")], 1200)), ("ozimda 12 mln bor kursi 12 000 dan", ([(12e6, None)], 12000)),
                 ("menda 12 mln bor 1$ = 12000", ([(12e6, None)], 12000)), ("naqd pulim 12 mln, 12000 kursda", ([(12e6, None)], 12000)),
                 ("mendagi pul 500$", ([(500, "USD")], None)), ("kartamdagi pul 5 mln", ([(5e6, None)], None)), ("balansim 500$", ([(500, "USD")], None)),
                 ("jami pulim 12 mln so'm va 300$", ([(12e6, "UZS"), (300, "USD")], None)), ("shaxsiy pulim 500$", ([(500, "USD")], None))]:
        ok(f(x) == w, x)
    for x in ("menda Alining 500$ bor", "Ali 500$ berdim kurs 12000", "O'zim Aliga 500$ berdim", "Ali o'zimdan 500$ oldi", "Hisobchi 500k berdim",
              "Alidan 500$ oldim kartamga", "kurs puli Ali 500k berdim"):
        ok(f(x) is None, "qarz yozuvi: " + x)
    for x in ("kurs 12000 dan", "kursni 12000 qil", "dollar kursi 12 000"):
        ok(parse_rate(x) == ("set", 12000), x)


async def test_own_bot():
    uid, st = 78, B.st
    st.upsert_user(uid, "Gap", None, allowed=1)
    st.set_rate(B.today().isoformat(), "USD", 12065)
    c = Client(uid, "Gap")
    await c.say("Ali 700$ berdim")
    await c.say("Vali akadan 800$ oldim")
    await c.say("Ozimdagi pul 12 000 000 so'm kurs 1200 dan")
    t = "\n".join(d.get("text") or "" for _, d in c.s.out)       # ikkita xabar: pul va kurs savoli
    ok(st.cash(uid)["UZS"]["amount"] == 12000000 and "<b>12 000 so'm</b> demoqchimisiz" in t, "pul yozildi, kurs so'raldi")
    ok(not st.rate_of(uid)[2] and len(st.people(uid)) == 2, "noto'g'ri kurs yozilmadi, yangi odam ochilmadi")
    t = await c.press("Ha, 1$ = 12 000")
    ok(st.rate_of(uid) == (12000, None, True) and "+$900" in t, "tugma bilan to'g'risi")
    t = await c.say("naqd 6 mln\nkurs 12100")
    ok(st.cash(uid)["UZS"]["amount"] == 6000000 and st.rate_of(uid)[0] == 12100, "ikki qatorda ham")
    t = await c.say("o'zimda bugungi savdodan 3 mln")
    await c.press("Bu o'zimdagi pul")
    ok(st.cash(uid)["UZS"]["amount"] == 3000000, "tushunilmagan gapda ham tugma bor")
    await c.cb("ce:set")
    await c.say("kurs 12000")
    ok(st.rate_of(uid)[0] == 12000 and st.cash(uid)["UZS"]["amount"] == 3000000, "pul so'ralganda kurs yozilsa ham")
    await c.cb("ce:set")
    await c.say("12 mln kurs 12200")
    ok(st.rate_of(uid)[0] == 12200 and st.cash(uid)["UZS"]["amount"] == 12000000, "tugmadan keyin ikkalasi")


async def test_rate():
    """Skrinshotdagi holat: haq 700$, qarz 800$, o'zida 12 mln so'm; 1$ ni 12 000 dan hisoblaydi."""
    for x, w in [("kurs 12000", ("set", 12000)), ("Kurs 12.050", ("set", 12050)), ("kurs 12,1 ming", ("set", 12100)), ("1$ = 12000", ("set", 12000)),
                 ("kurs mb", ("mb", None)), ("kurs", ("show", None)), ("kurs puli Ali 500k berdim", None), ("Ali 1$ berdim", None), ("Kursant 500k berdim", None)]:
        ok(parse_rate(x) == w, x)
    uid, st = 77, B.st
    st.upsert_user(uid, "Kurs", None, allowed=1)
    st.set_rate(B.today().isoformat(), "USD", 12065)
    c = Client(uid, "Kurs")
    await c.say("Ali 700$ berdim")
    await c.say("Vali akadan 800$ oldim")
    t = await c.say("naqd 12 mln")
    ok("Haq − qarz: −$100" in t, "faqat dollar qarz so'mga o'girilmaydi")
    ok("Asosiy qoldiq: +10 793 500 so'm (≈ +$895)" in t and "MB" in t, "MB kursida, ikkala valyutada")
    t = await c.say("kurs 12000")
    ok("sizning kursingiz" in t and "Asosiy qoldiq: +10 800 000 so'm (≈ +$900)" in t and "Markaziy bank: 12 065" in t, "o'z kursi")
    t = await c.press("dollarda ko'rsat")
    ok("Asosiy qoldiq: +$900 (≈ +10 800 000 so'm)" in t, "dollarda")
    t = await c.say("📊 Holat")
    ok("12 000 000 so'm (≈ $1 000)" in t and "+$900" in t and "1$ = 12 000 so'm, sizning kursingiz" in t, "holatda")
    st.set_rate("2099-01-01", "USD", 12500)
    ok(st.rate_of(uid)[0] == 12000, "MB o'zgarsa ham o'z kursi turadi")
    ok(st.rate_of(OWNER)[0] == 12500 and st.main_cur(OWNER) == "UZS", "boshqalarga ta'sir qilmaydi")
    st.x("DELETE FROM rates WHERE day='2099-01-01'")
    t = await c.say("kurs 120000")
    ok("o'xshamaydi" in t and st.rate_of(uid)[0] == 12000, "adashib yozilgan kurs olinmaydi")
    await c.say("12 100")
    ok(st.rate_of(uid)[0] == 12100, "keyin shunchaki son")
    await c.cb("kr:set")
    await c.say("Nodir 20$ berdim")
    ok(any(p["name"] == "Nodir" for p in st.people(uid)) and st.rate_of(uid)[0] == 12100, "savol paytida oddiy qarz yozuvi")
    t = await c.say("🗓 Hisobot")
    ok("Asosiy qoldiq: <b>+$" in t, "hisobotda ham dollarda")
    ws = load_workbook(io.BytesIO(report.build_xlsx(st, uid)[1]))["Umumiy"]
    row = next(r for r in ws.iter_rows(values_only=True) if r[0] and str(r[0]).startswith("Jami, 1$"))
    ok(row[0] == "Jami, 1$ = 12 100" and row[1] == st.conv(uid, st.summary(uid)["total"], "UZS"), "Excel'da bitta valyutada")
    t = await c.say("kurs mb")
    ok(not st.rate_of(uid)[2] and "MB" in t, "yana Markaziy bank")


async def test_bot():
    c, st = Client(), B.st
    await c.say("Ali 300$ berdim")
    t = await c.say("Vali akadan 500$ oldim")
    ok("O'zingizda" not in t, "pul kiritilmaguncha eskicha")
    t = await c.say("📊 Holat")
    ok("💰 Sof: <b>−$200</b>" in t and "Asosiy" not in t, "eski holat")
    await c.press("O'zimdagi pulni kiritish")
    t = await c.say("500$")
    ok("Haq − qarz: −$200" in t and "Asosiy qoldiq: +$300" in t, "foydalanuvchi misoli: −200 + 500 = 300")
    t = await c.say("📊 Holat")
    ok("💵 <b>O'zingizda</b>\n     $500" in t and "Asosiy qoldiq: +$300" in t, "holatda ham")

    t = await c.say("Ali 100$ qaytardi")
    ok("O'zingizda: <b>$600</b> (+$100)" in t and st.summary(OWNER)["total"]["USD"] == 30000, "qaytgan pul qo'shildi, asosiy qoldiq o'sha")
    t = await c.press("Pulimga tegmasin")
    ok("$500 (bu yozuv hisoblanmadi)" in t, "pulga tegmadi")
    t = await c.press("Pulimdan hisobla")
    ok("$600" in t, "qayta hisoblandi")
    await c.press("Bekor")
    ok(st.cash(OWNER)["USD"]["amount"] == 50000, "bekor qilinsa pul ham qaytadi")
    t = await c.say("01.11 Soli 50$ berdim")
    ok("O'zingizda" not in t and st.cash(OWNER)["USD"]["amount"] == 50000, "eski sanali qarz pulga tegmaydi")
    t = await c.say("Bobur 70$ qoldi")
    t = await c.press("U menga qarz")
    ok(st.cash(OWNER)["USD"]["amount"] == 50000 and "hisoblanmadi" in t, "boshlang'ich qoldiq pul harakati emas")
    t = await c.say("Ali 200k berdim")
    ok("O'zingizda" not in t, "so'm kiritilmagan — so'mga aralashmaydi")

    t = await c.say("kirim 200$ oylik")
    ok("Kirim: $200" in t and "<b>$700</b>" in t and "+$200 · oylik" in t, "kirim")
    await c.press("Bekor")
    ok(st.cash(OWNER)["USD"]["amount"] == 50000, "kirim bekor")
    await c.press("Chiqim")
    t = await c.say("30$ bozor")
    ok(st.cash(OWNER)["USD"]["amount"] == 47000, "chiqim tugma bilan")
    await c.cb("ce:out")
    await c.say("Nodir 20$ berdim")
    ok(any(p["name"] == "Nodir" for p in st.people(OWNER)) and st.cash(OWNER)["USD"]["amount"] == 45000, "savol paytida oddiy qarz yozuvi")
    t = await c.say("naqd 300")
    ok("qaysi summa" in t, "birligi yo'q — so'raladi")
    t = await c.press("300 000")
    ok(st.cash(OWNER)["UZS"]["amount"] == 300000 and st.cash(OWNER)["USD"]["amount"] == 45000, "so'm ham qo'shildi")
    t = await c.say("naqd 400$ va 1 mln")
    ok(st.cash(OWNER)["USD"]["amount"] == 40000 and st.cash(OWNER)["UZS"]["amount"] == 1000000, "ikki valyuta birdan")
    await c.press("Bekor")
    ok(st.cash(OWNER)["USD"]["amount"] == 45000 and st.cash(OWNER)["UZS"]["amount"] == 300000, "ikkalasi birdan bekor")

    await c.say("Karim 10$ berdim\nSalim 5$ berdim")
    t = await c.press("tasini yozish")
    ok("$435" in t, "ko'p qatorli yozuvda pul")
    t = await c.press("Pulimga tegmasin")
    ok(st.cash(OWNER)["USD"]["amount"] == 45000 and "$450" in t, "eski qarzlar to'plami — pulga tegmasin")
    t = await c.say("🗓 Hisobot")
    ok("O'zingizda: <b>300 000 so'm + $450" in t and "Asosiy qoldiq" in t, "hisobotda")
    ws = load_workbook(io.BytesIO(report.build_xlsx(st, OWNER)[1]))["Umumiy"]
    rows = {r[0]: r[1:3] for r in ws.iter_rows(values_only=True) if r[0]}
    s = st.summary(OWNER)
    ok(rows["O'zimdagi pul"] == (300000, 450) and rows["ASOSIY QOLDIQ"] == (s["total"]["UZS"], s["total"]["USD"] / 100), "Excel'da")
    t = await c.say("💵 Pulim")
    await c.press("yuritmaslik")
    ok(not st.cash(OWNER), "o'chirildi")
    await c.press("Qaytarish")
    ok(st.cash(OWNER)["USD"]["amount"] == 45000, "qaytdi")
    set_day(2026, 12, 25)
    # begona odam: boshqaning pulini ko'rmaydi va bekor qila olmaydi
    st.upsert_user(OTHER, "Boshqa", None, allowed=1)
    o, last = Client(OTHER, "Boshqa"), st.one("SELECT MAX(id) m FROM cash")["m"]
    t = await o.say("💵 Pulim")
    ok("hali kiritilmagan" in t and "$450" not in t, "begonada bo'sh")
    await o.cb(f"cu:{last}")
    ok(st.cash(OWNER)["USD"]["amount"] == 45000, "begona bekor qila olmaydi")
    t = await o.say("1 mln")
    ok(st.cash(OTHER)["UZS"]["amount"] == 1000000 and "Asosiy qoldiq: +1 000 000" in t, "tugmadan keyin shunchaki summa")
    ok(sum("Pulim</b>: o'zingizdagi" in str(d) for _, d in o.s.out) == 0, "yangilik xabari faqat bir marta")


if __name__ == "__main__":
    test_parse(), test_random(), test_own()
    asyncio.run(test_bot())
    asyncio.run(test_rate())
    asyncio.run(test_own_bot())
    print("hammasi o'tdi:", N["ok"])
