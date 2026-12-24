# Berdim-oldim: texnik hujjat

Umumiy tanishuv: [README](../README.md)

Shaxsiy qarz va haqlarni yuritadigan Telegram bot va uning Mini App'i («Daftar» tugmasi).
Jonli nusxa serverda `/opt/qarzbot` da ishlaydi (systemd xizmati `qarzbot`). Bu repo — o'sha kodning nusxasi (12.12.2026).

## Fayllar
- `bot.py` — bot (aiogram 3): yozuvni qoralama qilib ko'rsatadi, tugma bilan tasdiqlatadi, muddat eslatmalari, tungi zaxira.
- `parse.py` — matnni tushunish (LLMsiz): summa, valyuta (so'm / $), sana, ism, fe'l.
- `core.py` — SQLite baza; har foydalanuvchining o'z daftari.
- `web.py` — Mini App uchun API (aiohttp, bot jarayoni ichida); har so'rovda Telegram imzosi tekshiriladi.
- `static/` — Mini App sahifasi (`index.html`, `app.css`, `app.js`).
- `qarzbot.service` — systemd xizmati.
- `config.example.json` — sozlama namunasi. Haqiqiy `config.json` (token) faqat serverda turadi.

## Bu yerda yo'q narsalar
- Baza (`qarz.db`), zaxiralar, log va `config.json` — repoga kirmaydi.
- Sinovlar (`test_parse.py`, `test_core.py`, `test_bot.py`, `test_web.py`) va `dev_web.py` — hozircha faqat kod yozilgan kompyuterda; o'sha yerdan qo'shish kerak.

## O'rnatish
1. `python -m venv venv` va `venv/bin/pip install -r requirements.txt`.
2. `config.example.json` ni `config.json` qilib to'ldirish.
3. `qarzbot.service` ni `/etc/systemd/system/` ga qo'yib, `systemctl enable --now qarzbot`.
