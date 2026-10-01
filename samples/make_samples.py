"""Regenerate the sample watch exports with dates ending yesterday
(validate_day ignores days older than 28 days, so old samples go stale).

    python samples/make_samples.py
"""
import datetime as dt
import json
import random
from pathlib import Path

HERE = Path(__file__).parent
random.seed(1)
today = dt.date.today()


def rows(n, unworn=()):
    out = []
    for i in range(n, 0, -1):
        d = today - dt.timedelta(days=i)
        if i in unworn:
            out.append((d, random.randint(0, 400), 0))
        else:
            out.append((d, random.randint(3000, 12000), random.choice([0, 5, 12, 20, 35, 40, 45, 60])))
    return out


def write(name, rs, extra=""):
    with open(HERE / name, "w") as f:
        f.write("date,steps,exercise_minutes\n")
        for d, s, m in rs:
            f.write(f"{d.isoformat()},{s},{m}\n")
        f.write(extra)


write("watch_0_days.csv", [])
write("watch_3_days.csv", rows(3))
write("watch_10_days_with_unworn.csv", rows(10, unworn=(4, 7)))
write("watch_malformed_rows.csv", rows(9),
      "2026-13-45,5000,30\nnot-a-date,abc,10\n" + (today - dt.timedelta(days=12)).isoformat() + ",4000,\n")
json.dump({"days": [{"date": d.isoformat(), "steps": s, "exercise_minutes": m} for d, s, m in rows(8)]},
          open(HERE / "watch_8_days.json", "w"), indent=1)
print("Samples written to", HERE)
