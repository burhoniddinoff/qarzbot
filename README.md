# Berdim-oldim

A Telegram bot that keeps track of who owes whom. You write a normal sentence in Uzbek, such as "Ali 500k berdim 25.12 gacha"
(I lent Ali 500,000 until 25 December). The bot finds the name, the amount and the date, writes it into your ledger and reminds
you when the day comes.

<p>
  <img align="top" src="docs/rasm/suhbat.gif" width="300" alt="A debt is written as a normal sentence, the bot shows what it understood, and it is confirmed with a button">
  &nbsp;&nbsp;
  <img align="top" src="docs/rasm/mini.png" width="300" alt="The ledger as a Mini App: the main balance, what others owe you, what you owe, your own cash and the list of people">
</p>

Live bot: [@BerdimOldimBot](https://t.me/BerdimOldimBot), access is given on request ·
[O'zbekcha](README.uz.md) · [Technical notes, in Uzbek](docs/TEXNIK.md)

*The names and amounts in the pictures are samples.*

## What it understands

| You write | What happens |
|---|---|
| `Ali 500k berdim 25.12 gacha` | Ali owes you 500,000 so'm, due 25 December |
| `Ali 1000$ berdim 6 oyga bo'lib` | $1,000 split into six monthly payments, with a schedule |
| `Ali 200$ qaytardi` | the payment is taken off the nearest due date |
| `naqd 500$` | your own cash, so the bot can show what you really have |
| `kurs 12000` | your own dollar rate instead of the Central Bank's |

- So'm and dollars are kept apart. Amounts such as `2 mln` or `300 ming` and dates such as `ertaga` (tomorrow) work too.
- The bot first shows what it understood. Nothing is saved until you press the button.
- No language model is used: the text is parsed with plain rules in [parse.py](parse.py).

## What else it does

- **Reminders** three days before a payment, on the day and the day after, with a "paid" button.
- **A ledger inside Telegram** (Mini App): people, the history with each of them, new entries, light and dark theme.
- **A monthly report** and the whole ledger as an Excel file.
- **Feedback on your own message**: a saved entry gets a ✍ reaction, a settled account is celebrated with 🎉.

<p>
  <img align="top" src="docs/rasm/bolib.png" width="300" alt="A 1,000 dollar debt is split into six months and the bot prints the payment schedule">
  &nbsp;&nbsp;
  <img align="top" src="docs/rasm/mini_jadval.png" width="300" alt="The same schedule in the Mini App: two of six payments are closed, the next one is due today">
</p>

## Run your own

You need Python 3.12 or later and a bot token from @BotFather.

```bash
pip install -r requirements.txt
cp config.example.json config.json     # put in the token and your Telegram ID
python bot.py
```

`remind_hour` and `backup_hour` are hours of the day, for example 9 and 3. The nightly backup of the ledger is sent to you
in Telegram.

The Mini App also needs an HTTPS address that leads to `web_port`; write it into `webapp_url`. Without it the bot works, only
the ledger button is missing. A sample systemd service is in `qarzbot.service`.

```bash
python tests/test_cash.py       # tests work offline on a temporary database
python tests/test_plan.py
python tests/dev_web.py         # the Mini App in a browser with sample data: http://localhost:8067
```

## Privacy

Everyone sees only their own ledger. The Mini App checks Telegram's signature on every request. The data is an SQLite file on
your own server.

## Licence

[MIT](LICENSE)
