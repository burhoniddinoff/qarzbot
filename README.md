# Berdim-oldim

Qarz daftari boti. Oddiy gap bilan yozasiz: «Ali 500k berdim 25.12 gacha». Bot kimga, qancha va qachongacha
ekanini tushunib, daftarga yozadi va muddati kelganda eslatadi.

<p>
  <img align="top" src="docs/rasm/suhbat.gif" width="300" alt="Jonli ko'rinish: qarz oddiy gap bilan yoziladi, bot uni ajratib ko'rsatadi va tugma bilan tasdiqlanadi">
  &nbsp;&nbsp;
  <img align="top" src="docs/rasm/mini.png" width="300" alt="Daftar Mini App'i: jami haq va qarz, odamlar ro'yxati">
</p>

Bot: [@BerdimOldimBot](https://t.me/BerdimOldimBot) · [Texnik hujjat (dasturchi uchun)](docs/TEXNIK.md)

*Rasmlardagi ismlar va summalar namunaviy. Suhbat rasmlari bot kodining haqiqiy javoblaridan chizilgan.*

## Botga yozish

<p>
  <img align="top" src="docs/rasm/yozish.png" width="300" alt="Suhbat: qarz yoziladi, bot ism, summa va muddatni ajratib tasdiqlatadi">
  &nbsp;&nbsp;
  <img align="top" src="docs/rasm/holat.png" width="300" alt="Holat: kim sizga qarzdor, siz kimga qarzdorsiz va jami">
</p>

- Summa: `500k`, `2 mln`, `300 ming`, `100$`. So'm va dollar alohida yuritiladi.
- Muddat: `25.12 gacha`, `ertaga`, `1 haftaga`, `2 oyga`. Yozilmasa ham bo'ladi.
- Bo'lib to'lash: `Ali 1000$ berdim 6 oyga bo'lib`, `… har oy 25 da`, `… oyiga 200$ dan`. Jadval o'zi tuziladi.
- Bitta xabarda bir nechta qator yozilsa, hammasi birdan kiritiladi.
- Bot avval tushunganini ko'rsatadi, tugma bosilgandan keyingina yoziladi. Xato bo'lsa bekor qilinadi.
- Sun'iy intellekt ishlatilmaydi, matn oddiy qoidalar bilan ajratiladi.

| Buyruq | Nima chiqadi |
|---|---|
| `/holat` | jami: kim sizga, siz kimga |
| `/odamlar` | odamlar ro'yxati |
| `/muddatlar` | yaqin muddatlar va 30 kun ichida kutilayotgan pul |
| `/hisobot` | oylik hisobot (har oyning 1-kuni o'zi ham keladi) |
| `/excel` | butun daftar Excel faylda |
| `/yordam` | qanday yoziladi |

## Bo'lib to'lash

Qarz oylarga (yoki haftalarga) teng bo'linadi, farqi oxirgi to'lovga qo'shiladi. Har to'lovdan 3 kun oldin, kuni va ertasiga
eslatma keladi, unda «To'ladi» tugmasi bor. Qaytgan pul eng yaqin sanadagi to'lovdan boshlab yopib boradi. Kam yoki ko'p
to'lansa ham jadval o'zi to'g'rilanadi. Sanani surish, qoldiqni qayta bo'lish va jadvalni olib tashlash mumkin.

## Daftar (Mini App)

<p>
  <img align="top" src="docs/rasm/mini_odam.png" width="270" alt="Bitta odam sahifasi: u bilan hamma berdi-oldilar va qoldiq">
  <img align="top" src="docs/rasm/mini_yozish.png" width="270" alt="Yangi yozuv oynasi: berdim yoki oldim, summa, valyuta, muddat">
  <img align="top" src="docs/rasm/mini_tungi.png" width="270" alt="Daftarning tungi ko'rinishi">
</p>

«Daftar» tugmasi bilan ochiladi: odamlar, har biri bilan tarix, yangi yozuv. Kunduzgi va tungi ko'rinish Telegram
mavzusiga qarab almashadi.

## Kim nimani ko'radi

Har kimning daftari o'ziniki, boshqasi ko'ra olmaydi. Kirish bot egasining ruxsati bilan ochiladi. Mini App har so'rovda
Telegram imzosini tekshiradi.
