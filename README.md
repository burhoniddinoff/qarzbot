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
- Bitta xabarda bir nechta qator yozilsa, hammasi birdan kiritiladi.
- Bot avval tushunganini ko'rsatadi, tugma bosilgandan keyingina yoziladi. Xato bo'lsa bekor qilinadi.
- Sun'iy intellekt ishlatilmaydi, matn oddiy qoidalar bilan ajratiladi.

| Buyruq | Nima chiqadi |
|---|---|
| `/holat` | jami: kim sizga, siz kimga |
| `/odamlar` | odamlar ro'yxati |
| `/yordam` | qanday yoziladi |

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
