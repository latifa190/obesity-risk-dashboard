"""Usage: python seed_demo.py samples/demo_weights_losing.csv

Seed the local demo database used for report screenshots.
test-user-a: SYNTHETIC demo person (34-year-old woman, family history yes) with invented weigh-ins.
test-user-b: team member C's own questionnaire answers for exercise, age, gender, family history; her real
             Apple Watch days are added later through the activity page's file upload (real path)."""
import os, sys, pathlib, datetime as dt, csv
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))
import storage
e = storage.make_engine("sqlite:///" + os.environ.get("UI_CHECK_DB", str(HERE / "demo.db"))); storage.init_db(e)
a = storage.UserStore(e, "dev:test-user-a"); a.ensure_user()
a.save_profile(dict(age=34, gender=0, family_history=1, favc=1, fcvc=2, ncp=3, caec=1, smoke=0, ch2o=1,
                    scc=0, calc=1, mtrans=0, tue=2, faf=1, usual_activity_level=1))
a.set_height(165)
today = dt.date.today(); rows = list(csv.DictReader(open(sys.argv[1])))
n = len(rows); readings = [{"date": today - dt.timedelta(days=3 * (n - 1 - i)), "weight_kg": float(r["weight_kg"]) - 15}
                           for i, r in enumerate(rows)]
print("weights saved", a.save_weights(readings, "file"), readings[0], readings[-1])
