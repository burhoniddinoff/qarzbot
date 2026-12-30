# Berdim-oldim: texnik hujjat

Umumiy tanishuv: [o'zbekcha](../README.uz.md) · [English](../README.md)

Shaxsiy qarz va haqlarni yuritadigan Telegram bot va uning Mini App'i («Daftar» tugmasi).
Jonli nusxa serverda `/opt/qarzbot` da ishlaydi (systemd xizmati `qarzbot`). Bu repo — o'sha kodning nusxasi (24.12.2026).

## Fayllar
- `bot.py` — bot (aiogram 3): yozuvni qoralama qilib ko'rsatadi, tugma bilan tasdiqlatadi, muddat eslatmalari, tungi zaxira.
- `parse.py` — matnni tushunish (LLMsiz): summa, valyuta (so'm / $), sana, ism, fe'l.
- `core.py` — SQLite baza; har foydalanuvchining o'z daftari.
- `report.py` — oylik hisobot matni va Excel fayl (openpyxl). Faqat o'qiydi.
- `premium.py`, `premium.json` — botning o'z yozuvi va tugmalaridagi emojilar o'rniga premium belgi; Telegram olmasa oddiysi ketadi.
- `web.py` — Mini App uchun API (aiohttp, bot jarayoni ichida); har so'rovda Telegram imzosi tekshiriladi.
- `static/` — Mini App sahifasi (`index.html`, `app.css`, `app.js`).
- `qarzbot.service` — systemd xizmati.
- `config.example.json` — sozlama namunasi. Haqiqiy `config.json` (token) faqat serverda turadi.

## Bu yerda yo'q narsalar
- Baza (`qarz.db`), zaxiralar, log va `config.json` — repoga kirmaydi.
- 8-dekabrdagi eski sinovlar (`test_parse.py`, `test_core.py`, `test_bot.py`, `test_web.py`) — faqat kod yozilgan kompyuterda.

## Bo'lib to'lash qanday saqlanadi
- `plans` — jadval (kim, valyuta, yo'nalish, qaysi yozuvdan), `plan_items` — to'lovlar (sana, summa, eslatma bosqichi).
- To'langani saqlanmaydi: `Store.schedule()` uni yozuvlardan hisoblaydi. Jadvaldan keyingi har qaytarish eng yaqin sanadan
  yopadi, jadval qoldig'i umumiy qoldiqdan oshmaydi. Shu sabab bekor qilish va tahrirlashda alohida tuzatish kerak emas.
- `people.due` jadvalli odamda doim keyingi to'lov sanasi (`plan_due = 1`), shuning uchun ro'yxat va saralash o'zgarmagan.

## O'zidagi pul qanday hisoblanadi
- `cash` jadvali: `set` (hozir shuncha bor), `in` / `out` (kirim, chiqim), `off` (yuritilmasin), har valyutaga alohida.
- `Store.cash()` = oxirgi `set` + undan keyingi kirim/chiqim va qarz yozuvlari. Eski sanali yozuvlar va `ops.nocash = 1`
  (mol bilan berilgan, boshlang'ich qoldiq, tuzatish) hisobga kirmaydi.

## Kurs
- `users.rate`: foydalanuvchining o'z kursi, bo'sh bo'lsa `rates` dagi oxirgi Markaziy bank kursi (`Store.rate_of`).
- `users.main_cur`: qoldiq qaysi valyutada ko'rsatiladi (bo'sh = so'm). `Store.conv` faqat ko'rsatishda ishlatiladi, bazada
  hech narsa o'girilmaydi. Mini App'dagi `conv()` xuddi shu qoida bilan ishlaydi: birini o'zgartirsangiz, ikkinchisini ham.
- Bitta gapdagi pul va kursni `parse_own` ajratadi, qarz yozuvi bo'lsa `None` qaytaradi va gap `parse` ga o'tadi.
- Bankdagidan ikki barobardan ko'p farq qiladigan kurs qabul qilinmaydi (adashib yozilgan deb hisoblanadi),
  `Store.rate_near` nol tushib qolgan yoki ortiqcha yozilganini topib taklif qiladi.

## Sinovlar
- `python tests/test_cash.py` — o'zidagi pul, asosiy qoldiq va o'z kursi.
- `python tests/test_plan.py` — bo'lib to'lash, eslatma, hisobot, Excel (tarmoqqa chiqmaydi, vaqtinchalik baza).
- `python tests/dev_web.py` — Mini App'ni brauzerda ko'rish, namuna baza bilan: http://localhost:8067

## O'rnatish
1. `python -m venv venv` va `venv/bin/pip install -r requirements.txt`.
2. `config.example.json` ni `config.json` qilib to'ldirish.
3. `qarzbot.service` ni `/etc/systemd/system/` ga qo'yib, `systemctl enable --now qarzbot`.
