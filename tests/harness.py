"""Sinovlar uchun: vaqtinchalik baza va soxta Telegram sessiyasi (tarmoqqa chiqmaydi)."""
import json
import os
import sys
import tempfile
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="qarztest")
OWNER, OTHER = 1, 2
CFG = os.path.join(TMP, "config.json")
with open(CFG, "w", encoding="utf-8") as f:
    json.dump({"token": "123456:TEST", "owner_id": OWNER, "db": os.path.join(TMP, "qarz.db"), "webapp_url": "https://example.test/"}, f)
os.environ["QARZ_CFG"] = CFG

import core  # noqa: E402
import parse as _parse  # noqa: E402,F401

CLOCK = {"now": datetime(2026, 12, 24, 10, 0, tzinfo=core.TZ)}
core.now = lambda: CLOCK["now"]


def set_day(y, m, d, h=10):
    CLOCK["now"] = datetime(y, m, d, h, 0, tzinfo=core.TZ)


import bot as B  # noqa: E402
import report  # noqa: E402,F401
from aiogram import Bot  # noqa: E402
from aiogram.client.default import DefaultBotProperties  # noqa: E402
from aiogram.client.session.base import BaseSession  # noqa: E402
from aiogram.types import Chat, Message, Update  # noqa: E402

B.now = core.now


class Fake(BaseSession):
    def __init__(self):
        super().__init__()
        self.out, self.mid = [], 1000

    async def close(self):
        pass

    async def stream_content(self, *a, **k):
        yield b""

    async def make_request(self, bot, method, timeout=None):
        name = type(method).__name__
        d = {k: v for k, v in method.__dict__.items() if v is not None}
        self.out.append((name, d))
        if name in ("SendMessage", "EditMessageText", "SendDocument"):
            self.mid += 1
            txt = d.get("text")
            return Message(message_id=self.mid, date=core.now(), chat=Chat(id=d.get("chat_id") or OWNER, type="private"), text=txt).as_(bot)
        return True


class Client:
    """Bitta foydalanuvchi nomidan yozadi va tugma bosadi."""

    def __init__(self, uid=OWNER, name="Egasi"):
        self.uid, self.name, self.s = uid, name, Fake()
        self.bot = Bot("123456:TEST", session=self.s, default=DefaultBotProperties(parse_mode="HTML"))
        self.n = 0

    def _user(self):
        return {"id": self.uid, "is_bot": False, "first_name": self.name}

    async def feed(self, **kw):
        self.n += 1
        self.s.out.clear()
        await DP.feed_update(self.bot, Update.model_validate(dict(update_id=self.n, **kw), context={"bot": self.bot}))
        return self.s.out

    async def say(self, text):
        await self.feed(message={"message_id": self.n + 1, "date": int(core.now().timestamp()), "chat": {"id": self.uid, "type": "private"},
                                 "from": self._user(), "text": text})
        return self.last()

    async def press(self, label):
        """Oxirgi tugmalar orasidan matnida label bo'lganini bosadi."""
        data = next((b.callback_data for r in self.kb for b in r if label in b.text), None)
        assert data, f"«{label}» tugmasi yo'q: {[b.text for r in self.kb for b in r]}"
        return await self.cb(data)

    async def cb(self, data):
        await self.feed(callback_query={"id": "1", "from": self._user(), "chat_instance": "x", "data": data, "message": {
            "message_id": 5, "date": int(core.now().timestamp()), "chat": {"id": self.uid, "type": "private"}, "text": "x"}})
        return self.last()

    kb = []

    def last(self):
        ms = [d for n, d in self.s.out if n in ("SendMessage", "EditMessageText", "SendDocument")]
        if not ms:
            return ""
        for d in ms:
            rm = d.get("reply_markup")
            if getattr(rm, "inline_keyboard", None):
                self.kb = rm.inline_keyboard
                for r in self.kb:
                    for b in r:
                        assert not b.callback_data or len(b.callback_data.encode()) <= 64
        return ms[0].get("text") or ms[0].get("caption") or ""


DP = B.build_dp()
N = {"ok": 0}


def ok(cond, name):
    assert cond, "XATO: " + name
    N["ok"] += 1
