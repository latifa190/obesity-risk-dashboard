"""Daily activity records through the final pipeline (activity rule + binary-research-3).

Profiles A and B are SYNTHETIC: 70 days (1 Jan - 11 Mar 2026) of daily steps and exercise minutes written by
the team to resemble two adults (A: man, 29, family history yes; B: woman, 26, no family history). No real
person's data could be obtained, so they test how the rule and the model behave over time; they are not
evidence of how real users behave. Team member C is REAL: the dashboard's own export of the 27 days
(16 Oct - 11 Nov 2026) received through the nightly iPhone upload from a team member's own Apple Watch
(woman, 21, family history yes; questionnaire answer "1 to 2 days a week").
Run from the project root: python reports/hardware_eval/participants.py
"""
# ---------------------------------------------------------------------------
# WHAT THIS SCRIPT DOES (in plain words)
# It is NOT part of the app. It is the hardware-evaluation script behind the
# report's Apple Watch results for A, B and C (numbers and trajectory figure).
# For each of the three people (A, B synthetic; C real) it pretends to be every
# day in turn and asks: "If the user opened the app today, what would the
# activity rule (activity.py) choose, and what would the model estimate?"
#
# Inputs : reports/hardware_eval/data/  (participantA/B_corrected.csv, teamC_dashboard_export.csv)
# Outputs: reports/hardware_eval/results/participants.json  (all the numbers)
#          reports/hardware_eval/results/fig_trajectory_binary.png  (the figure)
# Uses: activity.py (Latifa), binary_model.py and inference.py (Shahad).
# ---------------------------------------------------------------------------
import csv, datetime as dt, json, sys
from pathlib import Path
import numpy as np
# Find the project folder so the app's own files can be imported.
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
# The SAME code the live app uses, so the results match what users would see.
import activity, binary_model as B
from inference import load_model
# Create the results folder if it doesn't exist yet.
OUT = Path(__file__).with_name("results"); OUT.mkdir(exist_ok=True)
# Load the trained model (models/ folder) once.
bundle = load_model()
# Data folder: can be given on the command line, otherwise the default one.
DATA = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "reports" / "hardware_eval" / "data"

# Reads A's or B's file (columns: date, steps, exercise_minutes).
def load_ab(path):
    days = []
    for r in csv.DictReader(open(path, encoding="utf-8-sig")):
        d = dt.date.fromisoformat(r["date"]); s = int(float(r["steps"])); m = float(r["exercise_minutes"])
        days.append({"date": d, "steps": s, "exercise_minutes": m, "valid_day": s >= activity.MIN_STEPS_WORN})
    return days

# Reads C's file, which is the dashboard's own export ("Mon 16 Oct" style dates,
# no year, so 2026 is added).
def load_c(path):
    days = []
    for r in csv.DictReader(open(path, encoding="utf-8-sig")):
        d = dt.datetime.strptime(r["Date"] + " 2026", "%a %d %b %Y").date(); s = int(r["Steps"]); m = float(r["Exercise minutes"])
        days.append({"date": d, "steps": s, "exercise_minutes": m, "valid_day": s >= activity.MIN_STEPS_WORN})
    return sorted(days, key=lambda x: x["date"])

# Each person: their days, their fixed profile (age, gender, family history),
# and their typed questionnaire answer (1 = "1 to 2 days a week") used as the fallback.
people = {"A": (load_ab(DATA / "participantA_corrected.csv"), (29, "Male", "yes"), 1),
          "B": (load_ab(DATA / "participantB_corrected.csv"), (26, "Female", "no"), 1),
          "C": (load_c(DATA / "teamC_dashboard_export.csv"), (21, "Female", "yes"), 1)}
res = {}
for k, (days, (age, g, fh), typed) in people.items():
    # First and last date in their file, and how many days count as worn (1,000+ steps).
    first, last = days[0]["date"], days[-1]["date"]
    worn = [d for d in days if d["steps"] >= activity.MIN_STEPS_WORN]
    traj = []
    # Step through every date, as if the app were opened on that date.
    for i in range((last - first).days + 1):
        today = first + dt.timedelta(days=i)
        # Keep only days the app would accept on that date (not future, not older than 28 days).
        valid = [d for d in days if activity.validate_day(d, today)]
        # The activity rule: 7+ worn days -> Watch answer, otherwise the typed answer.
        lvl, src, n = activity.resolve_activity_level(valid, typed)
        # The model's estimate (% with BMI 25+) and its range for that answer.
        # The model only sees "any exercise: yes/no" (any_activity in binary_model.py).
        p = B.predict(bundle, age, g, fh, lvl)["probability_bmi_25_plus"]
        lo, hi = B.predict_interval(bundle, age, g, fh, lvl)
        traj.append(dict(date=today.isoformat(), level=lvl, source=src, estimate=p, low=lo, high=hi))
    # Only the dates where the Watch answer was used.
    w = [t for t in traj if t["source"] == "watch"]
    levels = [t["level"] for t in w]
    # What the model actually receives: did they exercise at all (level above 0)?
    any_ex = [t["level"] > 0 for t in w]
    # Summary numbers for the report: worn days, exercise days, how often the
    # Watch answer changed, how often the MODEL INPUT changed, and the estimates seen.
    res[k] = dict(days=len(days), first=first.isoformat(), last=last.isoformat(), worn_days=len(worn),
                  not_worn=len(days) - len(worn), exercise_days=sum(d["exercise_minutes"] >= activity.ACTIVE_DAY_MINUTES and d["steps"] >= activity.MIN_STEPS_WORN for d in days),
                  max_exercise_minutes=max(d["exercise_minutes"] for d in days), mean_steps=float(np.mean([d["steps"] for d in worn])),
                  first_watch_date=w[0]["date"] if w else None, dates_with_watch_answer=len(w),
                  level_counts={int(l): levels.count(l) for l in sorted(set(levels))},
                  dates_none=int(sum(1 for a in any_ex if not a)), level_changes=int(sum(1 for a, b in zip(levels, levels[1:]) if a != b)),
                  model_input_changes=int(sum(1 for a, b in zip(any_ex, any_ex[1:]) if a != b)),
                  estimate_values=sorted({round(t["estimate"], 4) for t in w}),
                  typed_answer_estimate=B.predict(bundle, age, g, fh, typed)["probability_bmi_25_plus"], trajectory=traj)
    print(k, {x: v for x, v in res[k].items() if x != "trajectory"})
# Save every number to participants.json.
json.dump(res, open(OUT / "participants.json", "w"), indent=1)

# Draw the figure (A and B only): top = Watch answer over time, bottom = estimate with its range.
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt, matplotlib.dates as mdates
fig, axes = plt.subplots(2, 1, figsize=(10, 5.6), sharex=False, gridspec_kw={"height_ratios": [1, 1.3]})
col = {"A": "#2F6B4F", "B": "#B7791F"}
for k in ("A", "B"):
    T = [t for t in res[k]["trajectory"] if t["source"] == "watch"]
    d = [dt.date.fromisoformat(t["date"]) for t in T]
    axes[0].step(d, [t["level"] for t in T], where="post", color=col[k], label=f"Synthetic profile {k}")
    axes[1].plot(d, [100 * t["estimate"] for t in T], color=col[k], label=f"Synthetic profile {k}", drawstyle="steps-post")
    axes[1].fill_between(d, [100 * t["low"] for t in T], [100 * t["high"] for t in T], color=col[k], alpha=.15, step="post")
for ax in axes:
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d %b")); ax.spines[["top", "right"]].set_visible(False)
axes[0].set_yticks([0, 1, 2, 3]); axes[0].set_yticklabels(["None", "1–2 days", "2–4 days", "4–5 days"]); axes[0].set_ylabel("Exercise answer\nfrom the Watch")
axes[1].set_ylabel("Estimate: % with\nBMI ≥ 25 (range)"); axes[1].set_ylim(0, 70)
axes[0].legend(frameon=False, loc="upper right", ncol=2)
fig.tight_layout(); fig.savefig(OUT / "fig_trajectory_binary.png", dpi=200)
