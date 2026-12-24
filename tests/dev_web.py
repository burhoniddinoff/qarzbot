"""Mini App'ni brauzerda ko'rish: namuna baza (vaqtinchalik), imzosiz. python tests/dev_web.py -> http://localhost:8067"""
import asyncio
import os
import sys
import tempfile
from datetime import timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["QARZ_DEV"] = "1"
from core import Store, build_plan, today  # noqa: E402
from parse import add_months  # noqa: E402
from web import start_web  # noqa: E402

PORT = int(os.environ.get("PORT", 8067))


def sample(st):
    t = today()
    st.upsert_user(1, "Namuna", None, allowed=1, admin=1)
    st.set_rate(t.isoformat(), "USD", 12065.0)

    def add(name, kind, amount, cur, day, due=None, note=None, plan=None):
        same = [p for p in st.people(1) if p["name"] == name]
        pid = same[0]["id"] if same else st.add_person(1, name)
        oid = st.add_op(1, pid, kind, amount, cur, day, due, note)
        if plan:
            st.add_plan(1, pid, cur, 1 if kind == "lend" else -1, build_plan(amount, cur, plan, day), op_id=oid)
    d = add_months(t, -3)
    add("Ali", "lend", 100000, "USD", d, plan={"n": 6}, note="telefon uchun")
    add("Ali", "repaid", 16700, "USD", add_months(d, 1))
    add("Ali", "repaid", 10000, "USD", add_months(d, 2))
    add("Karim aka", "borrow", 24000000, "UZS", t, plan={"n": 12, "day": 5})
    add("Vali", "lend", 2000000, "UZS", t - timedelta(days=20), due=t + timedelta(days=2))
    add("Zafar", "lend", 50000, "USD", t - timedelta(days=5))
    add("Zafar", "lend", 1500000, "UZS", t - timedelta(days=4))


async def main():
    st = Store(os.path.join(tempfile.mkdtemp(prefix="qarzdev"), "qarz.db"))
    sample(st)
    await start_web(st, "123456:TEST", None, port=PORT)
    print(f"http://localhost:{PORT}", flush=True)
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main())
