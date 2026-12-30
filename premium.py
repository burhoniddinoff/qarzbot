"""Premium belgilar: bot yuborayotgan xabar va tugmalardagi oddiy emoji o'rniga harakatli premium nusxasi qo'yiladi.

Kod oddiy emoji bilan yozilaveradi, almashtirish shu yerda, Telegram'ga chiqishdan oldin bo'ladi. Shart: botning egasida Telegram Premium bor.
Premium tugasa yoki Telegram belgini olmasa xabar oddiy emoji bilan ketadi va bir soat shunday turadi. Xaritasi: premium.json {emoji: raqami}.
"""
import json
import logging
import os
import re
import time

from aiogram.client.default import Default
from aiogram.client.session.middlewares.base import BaseRequestMiddleware
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import InlineKeyboardMarkup, InputMedia, ReplyKeyboardMarkup

log = logging.getLogger("premium")
ENG_KOP = 90                                                # bitta xabarda 100 dan oshiq belgi bo'lsa Telegram bezaklarini tashlab yuboradi
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "premium.json"), encoding="utf-8") as _f:
    XARITA = json.load(_f)
_BIRI = "(?:" + "|".join("\ufe0f?".join(map(re.escape, e)) for e in sorted(XARITA, key=len, reverse=True)) + ")\ufe0f?"      # \ufe0f har joyda bo'lishi mumkin
BELGI, BOSHIDA = re.compile(_BIRI), re.compile(rf"\s*({_BIRI})\s*(?=[^\s\ufe0f])")
QISM = re.compile(r"(<(code|pre|tg-emoji)\b[^>]*>.*?</\2>|<[^>]*>)|([^<]+)", re.S)      # kod ichiga, teglarga va tayyor belgiga tegilmaydi
_yopiq = 0.0                                                # shu vaqtgacha oddiy emoji ketadi: Telegram premiumni rad etgan


def yoqiq():
    return time.monotonic() >= _yopiq


def raqami(e):
    return XARITA[e.replace("\ufe0f", "")]


def matn(html):
    """HTML matndagi emojilar <tg-emoji> ga o'raladi."""
    joy = ENG_KOP - len(re.findall(r"<\w", html))

    def biri(m):
        nonlocal joy
        joy -= 1
        return f'<tg-emoji emoji-id="{raqami(m[0])}">{m[0]}</tg-emoji>' if joy >= 0 else m[0]
    return QISM.sub(lambda m: m[1] or BELGI.sub(biri, m[3]), html)


def oddiy(html):
    """Tayyor belgilar ham oddiy emojisiga qaytadi."""
    return re.sub(r"</?tg-emoji\b[^>]*>", "", html)


def tugmalar(mk):
    """Tugma yozuvining boshidagi emoji uning belgisiga aylanadi."""
    maydon = {InlineKeyboardMarkup: "inline_keyboard", ReplyKeyboardMarkup: "keyboard"}.get(type(mk))
    if not maydon:
        return mk

    def biri(t):
        m = None if t.icon_custom_emoji_id else BOSHIDA.match(t.text)
        return t.model_copy(update={"text": t.text[m.end():], "icon_custom_emoji_id": raqami(m[1])}) if m else t
    return mk.model_copy(update={maydon: [[biri(t) for t in q] for q in getattr(mk, maydon)]})


def _almashtir(method, ish):
    """Matn yoki izoh (HTML bo'lsa) ish() dan o'tkaziladi. O'zgargan maydonlari qaytadi."""
    yangi = {}
    for maydon in ("text", "caption"):
        x, usul = getattr(method, maydon, None), getattr(method, "parse_mode", None)
        if x and (isinstance(usul, Default) or usul == "HTML") and (y := ish(x)) != x:
            yangi[maydon] = y
    rasm = getattr(method, "media", None)                   # xabar joyida almashganda izoh rasmning ichida bo'ladi
    if isinstance(rasm, InputMedia) and (y := _almashtir(rasm, ish)):
        yangi["media"] = rasm.model_copy(update=y)
    return yangi


class Premium(BaseRequestMiddleware):
    async def __call__(self, make_request, bot, method):
        global _yopiq
        if yoqiq():
            yangi, mk = _almashtir(method, matn), getattr(method, "reply_markup", None)
            if mk and (y := tugmalar(mk)) != mk:
                yangi["reply_markup"] = y
            try:
                return await make_request(bot, method.model_copy(update=yangi) if yangi else method)
            except TelegramBadRequest as e:
                if not re.search(r"emoji|icon|DOCUMENT_INVALID|premium", str(e), re.I):
                    raise
                log.warning("premium belgi o'tmadi: %s", e)
                _yopiq = time.monotonic() + 3600
        yangi = _almashtir(method, oddiy)
        return await make_request(bot, method.model_copy(update=yangi) if yangi else method)
