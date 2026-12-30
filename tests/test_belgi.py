"""Premium belgilar, ✍ reaksiya va hisob yopilganda 🎉 effekti."""
import asyncio
import re

from harness import B, OWNER, Client, N, ok

import premium
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import SendMessage

st = B.st


def reak(c):
    """Oxirgi harakatda qo'yilgan reaksiyalar: (xabar raqami, emoji yoki None)."""
    return [(d["message_id"], d["reaction"][0].emoji if d["reaction"] else None) for n, d in c.s.out if n == "SetMessageReaction"]


def effekt(c):
    return [d.get("message_effect_id") for n, d in c.s.out if n == "SendMessage"]


async def test_reaksiya():
    c = Client()
    c.bot.session.middleware(premium.Premium())
    t = await c.say("Anvar 500k berdim")
    mid = c.n
    ok("Yozildi" in t and reak(c) == [(mid, "✍")], "yozuv saqlansa ✍")
    ok(re.search(r'<tg-emoji emoji-id="\d+">✅</tg-emoji> <b>Yozildi</b>', t), "matnda premium belgi")
    ok(any(b.icon_custom_emoji_id and b.text == "Anvar" for r in c.kb for b in r), "tugmada premium belgi")
    await c.press("Bekor qilish")
    ok(reak(c) == [(mid, None)], "bekor qilinsa ✍ olinadi")
    await c.press("Qaytarish")
    ok(reak(c) == [(mid, "✍")], "qaytarilsa ✍ qaytadi")
    await c.say("/bekor")
    ok(reak(c) == [(mid, None)], "/bekor da ham olinadi")
    await c.press("Qaytarish")

    await c.say("Anvar")
    ok(reak(c) == [], "karta ochilganda reaksiya yo'q")
    await c.say("Anvar 700")                        # birligi noaniq: avval savol
    mid = c.n
    ok(reak(c) == [], "savol paytida reaksiya yo'q")
    while not reak(c):
        lab = next(b.text for r in c.kb for b in r)
        await c.press(lab)
    ok(reak(c) == [(mid, "✍")], "tugma bilan tugagan yozuvda ham odamning o'z xabariga")

    await c.say("01.12 Bobur 100$ berdim\n02.12 Bobur 50$ berdim")
    mid = c.n
    ok(reak(c) == [], "import ko'rinishida reaksiya yo'q")
    await c.press("tasini yozish")
    ok(reak(c) == [(mid, "✍")], "import yozilganda ✍")
    await c.press("Hammasini bekor")
    ok(reak(c) == [(mid, None)], "import bekor qilinganda olinadi")
    await c.press("Qaytarish")


async def test_effekt():
    c = Client()
    pid = next(p["id"] for p in st.people(OWNER) if p["name"] == "Bobur")
    t = await c.say("Bobur 100$ qaytardi")
    ok("yopildi" not in t and effekt(c) == [None], "qoldiq bor: effekt yo'q")
    t = await c.say("Bobur 50$ qaytardi")
    ok("Hisob yopildi" in t and effekt(c) == [B.BAYRAM] and reak(c), "matn bilan yopilganda effekt")
    await c.say("Bobur 70$ berdim")
    await c.cb(f"s:{pid}")
    t = await c.cb(f"s2:{pid}")
    ok("hisob yopildi" in t and effekt(c) == [B.BAYRAM], "tugma bilan yopilganda yangi xabarda effekt")
    ok(any(n == "DeleteMessage" for n, _ in c.s.out) and not st.bal(OWNER, pid), "so'roq xabari o'chadi, qoldiq nol")

    asl = c.s.make_request

    async def rad(bot, method, timeout=None):       # Telegram effektni olmasa javob baribir borishi kerak
        if getattr(method, "message_effect_id", None):
            raise TelegramBadRequest(method=method, message="Bad Request: EFFECT_ID_INVALID")
        return await asl(bot, method, timeout)
    c.s.make_request = rad
    await c.say("Bobur 30$ berdim")
    t = await c.say("Bobur 30$ qaytardi")
    ok("Hisob yopildi" in t and effekt(c) == [None], "effekt rad etilsa oddiy javob")


async def test_menyu():
    c = Client()
    for a, b in (("📊 Holat", "Holat"), ("📒 Odamlar", "Odamlar"), ("❓ Yordam", "Yordam"), ("⏰ Muddatlar", "Muddatlar")):
        ok(await c.say(a) == await c.say(b), f"«{b}» belgisiz ham o'sha tugma")
    c.bot.session.middleware(premium.Premium())
    await c.say("/yordam")
    mk = next(d["reply_markup"] for n, d in c.s.out if n == "SendMessage")
    ok(all(b.icon_custom_emoji_id and b.text[0].isalpha() for r in mk.keyboard for b in r), "pastki tugmalarda premium belgi")


async def test_premium():
    ok(premium.matn("<code>✅ 1</code> ✅") == f'<code>✅ 1</code> <tg-emoji emoji-id="{premium.raqami("✅")}">✅</tg-emoji>', "kod ichiga tegilmaydi")
    tayyor = premium.matn("🆕 <b>Ali</b> ⬆️")
    ok(premium.matn(tayyor) == tayyor, "tayyor belgi ikkinchi marta o'ralmaydi")
    ok(premium.matn("✅" * 130).count("<tg-emoji") == premium.ENG_KOP, "100 dan oshmaydi")
    c, p, ketdi = Client(), premium.Premium(), []

    async def yubor(bot, m):
        ketdi.append(m.text)
        if "tg-emoji" in m.text:
            raise TelegramBadRequest(method=m, message="Bad Request: DOCUMENT_INVALID")
    await p(yubor, c.bot, SendMessage(chat_id=1, text="✅ ok"))
    await p(yubor, c.bot, SendMessage(chat_id=1, text="✅ ok"))
    ok(ketdi[1:] == ["✅ ok", "✅ ok"], "rad etilsa oddiy emoji ketadi va bir soat shunday turadi")
    ketdi.clear()
    await p(yubor, c.bot, SendMessage(chat_id=1, text=premium.matn("🆕 Ali")))
    ok(ketdi == ["🆕 Ali"], "tayyor belgi ham oddiysiga qaytadi")
    premium._yopiq = 0.0


if __name__ == "__main__":
    asyncio.run(test_premium())
    asyncio.run(test_reaksiya())
    asyncio.run(test_effekt())
    asyncio.run(test_menyu())
    print("hammasi o'tdi:", N["ok"])
