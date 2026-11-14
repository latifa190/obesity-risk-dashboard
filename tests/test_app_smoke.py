"""End-to-end smoke test of the Streamlit app with developer login and SQLite."""
import os

import pytest
from streamlit.testing.v1 import AppTest

from conftest import ROOT


@pytest.fixture
def app(tmp_path):
    import streamlit as st
    st.cache_resource.clear()        # fresh DB engine per test (get_engine is cached)
    os.chdir(ROOT)
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.secrets["app"] = {"dev_auth": True}
    at.secrets["database"] = {"url": f"sqlite:///{tmp_path / 'app.db'}"}
    return at


def test_login_profile_and_assessment_flow(app):
    at = app.run()
    assert not at.exception
    assert any("Continue as test user" in b.label for b in at.button)
    at.button[0].click().run()                      # log in as test-user-a
    assert not at.exception
    assert any("Hi" in t.value for t in at.title)

    at.switch_page("app_pages/profile.py").run()
    assert not at.exception
    sb = at.selectbox
    at.number_input[0].set_value(23)
    for box in sb:
        box.select_index(1)
    next(b for b in at.button if b.label == "Save my answers").click().run()
    assert not at.exception                                   # not saved without the confirmation tick
    assert any("tick the box" in w.value for w in at.warning)
    at.checkbox[0].check()
    next(b for b in at.button if b.label == "Save my answers").click().run()
    assert not at.exception
    assert any("Your questionnaire is saved" in s.value for s in at.success)
    assert not any(b.label == "Save my answers" for b in at.button)       # read-only from now on
    assert len(at.table) == 1 and "23" in at.table[0].value.to_string()

    at.switch_page("app_pages/assessment.py").run()
    btn = next(b for b in at.button if b.label in ("Get my assessment", "Update my assessment"))
    assert not btn.disabled
    btn.click().run()
    assert not at.exception
    assert any("Survey-based BMI threshold estimate" in m.value for m in at.markdown)
    assert any("the average adult in the survey" in m.value for m in at.markdown)

    # what-if: change activity, nothing new saved
    assert any("likely range" in m.value.lower() for m in at.markdown)          # a range, not a bare number
    assert any("General guidance on your habits" in h.value for h in at.subheader)
    assert any("not** a prediction" in c.value for c in at.caption)
    radio = at.radio(key="wi_active")
    other = next(o for o in radio.options if o != radio.value)
    radio.set_value(other).run()
    assert not at.exception
    assert any("With the other option" in i.value for i in at.info)
    at.switch_page("app_pages/history.py").run()
    assert not at.exception
    assert len(at.table) == 1 and len(at.table[0].value) == 1


def test_assessment_page_with_empty_profile_does_not_crash(app):
    at = app.run()
    at.button[0].click().run()
    at.switch_page("app_pages/assessment.py").run()
    assert not at.exception
    assert any("Please finish your questionnaire" in w.value for w in at.warning)


def test_physician_sees_only_shared_patient(app):
    app.secrets["app"] = {"dev_auth": True,
                          "physician_emails": ["test-physician@example.com"]}
    at = app.run()
    at.button[0].click().run()                      # test-user-a
    at.switch_page("app_pages/account.py").run()
    at.text_input[0].set_value("test-physician@example.com")
    next(b for b in at.button if b.label == "Share").click().run()
    assert not at.exception
    assert any("Shared with" in s.value for s in at.success)

    at.session_state["dev_user"] = "test-physician"
    at.run()                                        # nav now includes the physician page
    at.switch_page("app_pages/physician.py").run()
    assert not at.exception
    assert any("My patients" in t.value for t in at.title)
    assert len(at.selectbox) == 1 and len(at.selectbox[0].options) == 1
    with pytest.raises(ValueError):                # physicians get the focused view only
        at.switch_page("app_pages/profile.py")


def test_non_physician_cannot_open_physician_page(app):
    at = app.run()
    at.button[0].click().run()
    with pytest.raises(Exception):                 # not in st.navigation for non-physicians
        at.switch_page("app_pages/physician.py").run()
        assert at.exception


def test_phone_link_on_account_page(app):
    app.secrets["phone_upload"] = {"supabase_url": "https://example-ref.supabase.co/rest/v1/",
                                   "api_key": "sb_publishable_test"}
    at = app.run()
    at.button[0].click().run()
    at.switch_page("app_pages/account.py").run()
    assert not at.exception
    next(b for b in at.button if b.label == "Create phone link code").click().run()
    assert not at.exception
    codes = [c.value for c in at.code]
    assert "https://example-ref.supabase.co/rest/v1/rpc/submit_activity" in codes
    assert "sb_publishable_test" in codes and len(codes) == 3       # url, key, private code
    assert any("iPhone connected since" in s.value for s in at.success)
    at.run()                                                         # code is shown only once
    assert len(at.code) == 0
    next(b for b in at.button if b.label == "Disconnect iPhone").click().run()
    assert not at.exception
    assert not any("iPhone connected" in s.value for s in at.success)


def test_upload_history_on_activity_page(app, tmp_path):
    import datetime as dt
    import storage
    app.secrets["phone_upload"] = {"supabase_url": "https://example-ref.supabase.co/rest/v1/",
                                   "api_key": "sb_publishable_test"}
    at = app.run()
    at.button[0].click().run()
    at.switch_page("app_pages/activity.py").run()
    assert not at.exception
    assert not any("Automatic sync" in h.value for h in at.subheader)   # not connected yet
    at.switch_page("app_pages/account.py").run()
    next(b for b in at.button if b.label == "Create phone link code").click().run()
    at.switch_page("app_pages/activity.py").run()
    assert not at.exception
    assert any("No automatic uploads" in i.value for i in at.info)

    engine = storage.make_engine(f"sqlite:///{tmp_path / 'app.db'}")
    with engine.begin() as c:
        user = c.execute(storage.select(storage.phone_upload_tokens.c.user_id)).scalar_one()
        now = dt.datetime.now(dt.timezone.utc)
        for hours, status, saved, worn in ((50, "ok", 14, 9), (2, "empty", 0, 0)):
            c.execute(storage.phone_uploads.insert().values(
                user_id=user, received_at=now - dt.timedelta(hours=hours), status=status,
                rows_received=saved, rows_saved=saved, days_worn=worn,
                first_day=now.date() - dt.timedelta(days=13) if saved else None,
                last_day=now.date() if saved else None,
                message=None if saved else "No days in the upload (was the iPhone locked?)"))
    at.run()
    assert not at.exception
    assert any("saved nothing" in e.value for e in at.error)
    assert any("Last synced" in m.value for m in at.markdown)
    hist = at.dataframe[0].value                                    # upload history
    assert list(hist["Result"]) == ["No days sent", "Saved"]
    assert any("No days recorded" in i.value for i in at.info)       # no days saved yet

    store = storage.UserStore(engine, user)
    today = dt.date.today()
    store.save_activity_days([{"date": today - dt.timedelta(days=i),
                               "steps": 500 if i == 1 else 8000 + i,
                               "exercise_minutes": 45 if i % 2 == 0 else 10,
                               "valid_day": i != 1}
                              for i in range(9)])
    at.run()
    assert not at.exception
    days = at.dataframe[-1].value                                   # recorded days
    assert len(days) == 9 and days["Date"][0] == f"{today:%a %d %b}"
    assert list(days["Watch worn?"][:3]) == ["Yes", "No", "Yes"]
    assert list(days["Exercise day?"][:3]) == ["Yes", "–", "Yes"]
    assert list(days["Used for your result?"]).count("Yes") == 7
    assert days["Used for your result?"][1] == "" and days["Used for your result?"][8] == ""

    store.save_activity_days([{"date": today + dt.timedelta(days=3), "steps": 9000,
                               "exercise_minutes": 40, "valid_day": False}])
    at.run()
    assert len(at.dataframe[-1].value) == 9                         # future day not listed
    assert any("dated in the future" in w.value for w in at.warning)


def test_weight_page_and_status_panel(app, tmp_path):
    import datetime as dt
    import storage
    at = app.run()
    at.button[0].click().run()
    at.switch_page("app_pages/weight.py").run()
    assert not at.exception
    assert any("complete the questionnaire" in i.value for i in at.info)       # needs age first

    engine = storage.make_engine(f"sqlite:///{tmp_path / 'app.db'}")
    user = "dev:test-user-a"
    s = storage.UserStore(engine, user)
    answers = {"age": 29, "gender": 1, "family_history": 1, "favc": 0, "fcvc": 3, "ncp": 3, "caec": 1,
               "smoke": 0, "ch2o": 3, "scc": 1, "calc": 0, "mtrans": 4, "tue": 0, "usual_activity_level": 3}
    s.save_profile(answers)
    at.run()
    assert not at.exception
    assert any(b.label == "Start tracking" for b in at.button)
    at.number_input[0].set_value(175.0)
    at.checkbox[0].check()
    next(b for b in at.button if b.label == "Start tracking").click().run()
    assert not at.exception
    assert s.get_body_profile()["height_cm"] == 175.0
    assert any("first weigh-in" in i.value for i in at.info)

    today = dt.date.today()
    s.save_weights([{"date": today - dt.timedelta(days=d), "weight_kg": 100 + d * 0.07} for d in range(0, 29, 3)], "file")
    at.run()
    assert not at.exception
    labels = " ".join(m.value for m in at.markdown)
    assert "Obesity (level 1)" in labels and "57–76 kg" in labels                 # BMI 32.7, healthy range
    assert any("going down" in x.value for x in at.success)                        # 0.5 kg/week loss detected

    # the assessment shows the model estimate and, separately, the measured BMI (never mixed)
    at.switch_page("app_pages/assessment.py").run()
    next(b for b in at.button if b.label in ("Get my assessment", "Update my assessment")).click().run()
    assert not at.exception
    body = " ".join(m.value for m in at.markdown)
    assert "people like you have BMI ≥ 25" in body
    # measured BMI is kept off the assessment page (only a link to the Weight & BMI page)
    assert not any("32.7" in x.value for x in list(at.info) + list(at.markdown))
    assert not any("separately recorded BMI" in x.value for x in list(at.info) + list(at.markdown))
    # Home shows it as its own tile, separate from the model estimate
    at.switch_page("app_pages/home.py").run()
    assert not at.exception
    home = " ".join(m.value for m in at.markdown)
    assert "Measured BMI" in home and "32.7" in home

    # under-20 users (only possible for profiles saved before the 20-61 rule): page switched off
    with engine.begin() as c:
        c.execute(storage.profiles.delete().where(storage.profiles.c.user_id == user))
        c.execute(storage.profiles.insert().values(user_id=user, **{**answers, "age": 17}))
    at.switch_page("app_pages/weight.py").run()
    assert not at.exception and any("available from age 20" in i.value for i in at.info)


def test_questionnaire_is_saved_once_and_survives_reload_and_relogin(app, tmp_path):
    """Save once; a refresh, a log-out/log-in and a new session all show the original answers,
    and nothing in the app can overwrite them."""
    import storage
    at = app.run()
    at.button[0].click().run()
    at.switch_page("app_pages/profile.py").run()
    at.number_input[0].set_value(30)
    for box in at.selectbox:
        box.select_index(0)
    at.checkbox[0].check()
    next(b for b in at.button if b.label == "Save my answers").click().run()
    assert not at.exception
    engine = storage.make_engine(f"sqlite:///{tmp_path / 'app.db'}")
    s = storage.UserStore(engine, "dev:test-user-a")
    original = s.get_profile()
    assert original["age"] == 30

    at.run()                                                     # refresh
    assert not any(b.label == "Save my answers" for b in at.button)
    at.sidebar.button[0].click().run()                           # log out
    at.button[0].click().run()                                   # log back in
    at.switch_page("app_pages/profile.py").run()
    assert not at.exception and not any(b.label == "Save my answers" for b in at.button)
    assert any("Your questionnaire is saved" in x.value for x in at.success)

    with pytest.raises(storage.ProfileLockedError):               # a repeated request changes nothing
        s.save_profile({**{k: original[k] for k in storage.PROFILE_COLUMNS}, "age": 45})
    assert s.get_profile() == original


def test_old_seven_group_result_is_flagged_as_outdated(app, tmp_path):
    """Users whose newest saved result predates the current model see a clear notice on Home."""
    import schema
    import storage
    at = app.run()
    at.button[0].click().run()
    s = storage.UserStore(storage.make_engine(f"sqlite:///{tmp_path / 'app.db'}"), "dev:test-user-a")
    snap = {"age": 30, "gender": 0, "family_history": 1, "favc": 1, "fcvc": 2, "ncp": 3, "caec": 1, "smoke": 0,
            "ch2o": 2, "scc": 0, "calc": 0, "mtrans": 0, "tue": 2}
    s.save_profile({**snap, "usual_activity_level": 1})
    s.save_assessment({"activity_level_used": 1, "activity_source": "typed", "activity_days_used": 0,
                       "predicted_class": "Overweight_Level_II",
                       "probabilities": {c: (0.4 if c == "Overweight_Level_II" else 0.1) for c in schema.CATEGORY_LABELS},
                       "confidence_label": "Moderate", "top_factors": [], "model_version": "1.0.0",
                       "profile_snapshot": {**snap, "faf": 1}})
    at.switch_page("app_pages/home.py").run()
    assert not at.exception
    assert any("earlier version of the model" in w.value for w in at.warning)


def test_profile_saved_with_age_below_limit_does_not_crash(app, tmp_path):
    """Profiles saved before the 20-61 rule (e.g. age 17) must still open on every page."""
    import storage
    at = app.run()
    at.button[0].click().run()
    engine = storage.make_engine(f"sqlite:///{tmp_path / 'app.db'}")
    answers = {"age": 17, "gender": 1, "family_history": 1, "favc": 0, "fcvc": 3, "ncp": 3, "caec": 1,
               "smoke": 0, "ch2o": 3, "scc": 1, "calc": 0, "mtrans": 4, "tue": 0, "usual_activity_level": 3}
    with engine.begin() as c:                      # written directly: save_profile now refuses ages under 20
        c.execute(storage.profiles.insert().values(user_id="dev:test-user-a", **answers))
    for page in ("app_pages/home.py", "app_pages/profile.py", "app_pages/assessment.py", "app_pages/weight.py",
                 "app_pages/history.py"):
        at.switch_page(page).run()
        assert not at.exception, page


def _save_questionnaire_and_assess(at, age=23):
    at.switch_page("app_pages/profile.py").run()
    at.number_input[0].set_value(age)
    for box in at.selectbox:
        box.select_index(1)
    at.checkbox[0].check()
    next(b for b in at.button if b.label == "Save my answers").click().run()
    at.switch_page("app_pages/assessment.py").run()
    next(b for b in at.button if b.label in ("Get my assessment", "Update my assessment")).click().run()
    assert not at.exception
    return at


def test_repeated_assessment_with_same_inputs_is_not_duplicated(app):
    at = app.run()
    at.button[0].click().run()
    _save_questionnaire_and_assess(at)
    at.button(key="run_assessment").click().run()          # press again, nothing changed
    assert not at.exception
    assert any("no duplicate was added" in i.value for i in at.info)
    at.switch_page("app_pages/history.py").run()
    assert len(at.table[0].value) == 1                     # still exactly one saved result


def test_history_caption_does_not_promise_age_updates(app):
    at = app.run()
    at.button[0].click().run()
    _save_questionnaire_and_assess(at)
    at.switch_page("app_pages/history.py").run()
    assert not any("birthday" in c.value for c in at.caption)


def test_physician_review_flow_end_to_end(app):
    """Patient saves a result and shares it; the physician sees that result, leaves a note,
    and the note appears on the patient's History page."""
    app.secrets["app"] = {"dev_auth": True, "physician_emails": ["test-physician@example.com"]}
    at = app.run()
    at.button[0].click().run()                                          # patient: test-user-a
    _save_questionnaire_and_assess(at)
    at.switch_page("app_pages/account.py").run()
    at.text_input[0].set_value("test-physician@example.com")
    next(b for b in at.button if b.label == "Share").click().run()
    saved_metric_source = at.session_state["dev_user"]
    assert saved_metric_source == "test-user-a"

    at.session_state["dev_user"] = "test-physician"
    at.run()
    at.switch_page("app_pages/physician.py").run()
    assert not at.exception
    assert any("BMI ≥ 25" in m.label for m in at.metric)
    assert any("Likely range" in c.value for c in at.caption)          # same range the patient sees
    at.text_area[0].set_value("Looks consistent with your questionnaire.")
    next(b for b in at.button if b.label == "Mark as reviewed").click().run()
    assert not at.exception

    at.session_state["dev_user"] = "test-user-a"
    at.run()
    at.switch_page("app_pages/history.py").run()
    assert not at.exception
    assert any("Looks consistent with your questionnaire." in i.value for i in at.info)


def test_uae_context_page_shows_a_sourced_figure(app):
    at = app.run()
    at.button[0].click().run()
    at.switch_page("app_pages/uae_context.py").run()
    assert not at.exception
    assert any("BMI of 30 or more" in c.value for c in at.caption)      # threshold difference explained
    assert any("Source:" in c.value for c in at.caption)


def test_uae_lookup_falls_back_to_broader_groups():
    import pandas as pd
    import uae_context
    t = pd.DataFrame([{"age_band": "30-44", "gender": "All", "nationality_group": "All", "prevalence_pct": 49.0,
                       "source": "s", "year": 2021}])
    hit = uae_context.lookup("30-44", "Female", "Emirati", table=t)
    assert hit["prevalence_pct"] == 49.0 and hit["matched_on"]["gender"] == "All"
    assert uae_context.lookup("60+", "Male", "Emirati", table=t.iloc[0:0]) is None
