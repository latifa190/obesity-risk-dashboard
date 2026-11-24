"""Write ILLUSTRATIVE weight files for demonstrating the Weight & BMI page.

These are NOT measurements of any real person. Use them only in a demo account
that is introduced to the audience as a scenario, never as participant data.

    python samples/make_weight_demo.py                 # files ending today
    python samples/make_weight_demo.py 2026-11-25      # files ending on the demo date

Each scenario has a weigh-in about every 3 days for 6 weeks, with normal
day-to-day ups and downs added, so the trend rule has enough data:
    demo_weights_losing.csv   ~0.4 kg/week down  (pair with healthy questionnaire answers)
    demo_weights_stable.csv   no real change      (shows "No clear change yet")
    demo_weights_gaining.csv  ~0.4 kg/week up
"""
# ---------------------------------------------------------------------------
# Plain words: makes three made-up weight files (losing, stable, gaining) for
# demonstrating the Weight & BMI page's chart and trend message. Import them on
# the Weight page with "Import past weigh-ins from a file". The files are not
# stored in the repository; run this script to create them.
# ---------------------------------------------------------------------------
import datetime as dt
import random
import sys
from pathlib import Path

# End date: from the command line, or today.
end = dt.date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else dt.date.today()
out = Path(__file__).parent
# Fixed seed so the made-up numbers are the same every run.
random.seed(2026)
# Each scenario: name, starting weight (kg), change per week (kg).
for name, start, per_week in (("losing", 101.0, -0.4), ("stable", 96.0, 0.0), ("gaining", 92.0, 0.4)):
    lines = ["date,weight_kg"]
    # A weigh-in every 3 days over 42 days (6 weeks).
    for d in range(42, -1, -3):
        day = end - dt.timedelta(days=d)
        # Steady change plus up to +/-0.6 kg of normal day-to-day wobble.
        w = start + per_week / 7 * (42 - d) + random.uniform(-0.6, 0.6)
        lines.append(f"{day.isoformat()},{w:.1f}")
    (out / f"demo_weights_{name}.csv").write_text("\n".join(lines) + "\n")
    print("wrote", out / f"demo_weights_{name}.csv", f"({lines[1]} ... {lines[-1]})")
