# Berdim-oldim

Qarz daftari boti. Oddiy gap bilan yozasiz: «Ali 500k berdim 25.12 gacha». Bot kimga, qancha va qachongacha
ekanini tushunib, daftarga yozadi va muddati kelganda eslatadi.

<p>
  <img align="top" src="docs/rasm/suhbat.gif" width="300" alt="Jonli ko'rinish: qarz oddiy gap bilan yoziladi, bot uni ajratib ko'rsatadi va tugma bilan tasdiqlanadi">
  &nbsp;&nbsp;
  <img align="top" src="docs/rasm/mini.png" width="300" alt="Daftar Mini App'i: asosiy qoldiq, jami haq va qarz, o'zimdagi pul, odamlar ro'yxati">
</p>

Bot: [@BerdimOldimBot](https://t.me/BerdimOldimBot) · [English](README.md) · [Texnik hujjat (dasturchi uchun)](docs/TEXNIK.md)

*Rasmlardagi ismlar va summalar namunaviy. Suhbat rasmlari bot kodining haqiqiy javoblaridan chizilgan.*

## Yangilanishlar

| Sana | Nima o'zgardi |
|---|---|
| 31.12.2026 | Yozuv saqlanganda o'z xabaringizda ✍ belgisi turadi, hisob yopilganda ekranda 🎉 chiqadi; yozuv va tugmalarda harakatli belgilar |
| 24.12.2026 | Pul va kurs bitta gapda tushuniladi: «ozimdagi pul 12 mln kurs 12000 dan». Adashgan kursga to'g'risi taklif qilinadi |
| 24.12.2026 | [Dollar kursi](#dollar-kursi): o'z kursingizni kiritish, qoldiqni so'mda yoki dollarda ko'rish |
| 24.12.2026 | [O'zimdagi pul](#ozimdagi-pul): cho'ntakdagi pul ham hisobga olinadi va asosiy qoldiq chiqadi |
| 24.12.2026 | [Bo'lib to'lash](#bolib-tolash): qarz oylarga bo'linadi, jadval va eslatmalar o'zi tuziladi |
| 24.12.2026 | Oylik hisobot (`/hisobot`) va butun daftar Excel faylda (`/excel`) |
| 12.12.2026 | Bot va Mini App kodi GitHub'ga qo'yildi |

Hamma o'zgarishlar: [commitlar ro'yxati](https://github.com/burhoniddinoff/qarzbot/commits/main).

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
| `/pulim` | o'zingizdagi pul va asosiy qoldiq |
| `/kurs` | dollar kursi: o'zingizniki yoki Markaziy bank |
| `/odamlar` | odamlar ro'yxati |
| `/muddatlar` | yaqin muddatlar va 30 kun ichida kutilayotgan pul |
| `/hisobot` | oylik hisobot (har oyning 1-kuni o'zi ham keladi) |
| `/excel` | butun daftar Excel faylda |
| `/yordam` | qanday yoziladi |

## Bo'lib to'lash

<p>
  <img align="top" src="docs/rasm/bolib.png" width="300" alt="Suhbat: 1000 dollar 6 oyga bo'lib yoziladi, bot to'lovlar jadvalini chiqaradi, qaytgan pul jadvaldan yopiladi">
  &nbsp;&nbsp;
  <img align="top" src="docs/rasm/mini_jadval.png" width="300" alt="Mini App'da bo'lib to'lash jadvali: 6 to'lovdan 2 tasi yopilgan, keyingisi bugun, «To'ladi» tugmasi">
</p>

Qarz oylarga (yoki haftalarga) teng bo'linadi, farqi oxirgi to'lovga qo'shiladi. Har to'lovdan 3 kun oldin, kuni va ertasiga
eslatma keladi, unda «To'ladi» tugmasi bor. Qaytgan pul eng yaqin sanadagi to'lovdan boshlab yopib boradi. Kam yoki ko'p
to'lansa ham jadval o'zi to'g'rilanadi. Sanani surish, qoldiqni qayta bo'lish va jadvalni olib tashlash mumkin.

## O'zimdagi pul

<p>
  <img align="top" src="docs/rasm/pulim.png" width="300" alt="Suhbat: naqd 500 dollar deb yoziladi, haq 300 va qarz 500 bo'lgani uchun asosiy qoldiq 300 dollar chiqadi, qaytgan 100 dollar pulga qo'shiladi">
  &nbsp;&nbsp;
  <img align="top" src="docs/rasm/mini_pul.png" width="300" alt="Mini App'da o'zimdagi pul oynasi: hozirgi summa, kirim, chiqim va oxirgi harakatlar">
</p>

`naqd 500$` deb yozilsa, bot asosiy qoldiqni ham ko'rsatadi: sizga qarzlar − sizning qarzingiz + o'zingizdagi pul.
Masalan haq $300, qarz $500, cho'ntakda $500 bo'lsa, asosiy qoldiq $300. Keyin qarz berilsa yoki pul qaytsa, bu summa
o'zi o'zgaradi. Qarz bo'lmagan harakatlar: `kirim 200$ oylik`, `chiqim 50k bozor`. Pul emas, mol berilgan bo'lsa,
yozuv ostidagi «Pulimga tegmasin» tugmasi bosiladi.

## Dollar kursi

<p>
  <img align="top" src="docs/rasm/kurs.png" width="300" alt="Suhbat: ozimdagi pul 12 mln kurs 12000 dan deb yoziladi, pul va kurs birdan saqlanadi, asosiy qoldiq 900 dollar chiqadi">
  &nbsp;&nbsp;
  <img align="top" src="docs/rasm/mini_kurs.png" width="300" alt="Mini App'da dollar kursi oynasi: mening kursim yoki Markaziy bank, natija darrov ko'rinadi">
</p>

So'm va dollar aralash bo'lsa, asosiy qoldiq bitta valyutaga keltiriladi. Odatda Markaziy bank kursi olinadi. `kurs 12000` deb
yozilsa, hisob o'z kursingizda yuradi, `kurs mb` deb yozilsa, bank kursiga qaytadi. Qoldiqni so'mda yoki dollarda ko'rsatish
tugma bilan almashadi. Pul va kursni bitta gapda yozsa ham bo'ladi: `o'zimdagi pul 12 mln kurs 12000`.
Kurs `1200` kabi adashib yozilsa, bot to'g'risini so'raydi. Qarzlarning o'zi doim o'z valyutasida qoladi.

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

## Litsenziya

[MIT](LICENSE): kodni bepul ishlatish, o'zgartirish va tarqatish mumkin.
