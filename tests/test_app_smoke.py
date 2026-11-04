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
    assert not at.exception
    assert any("Your answers are saved" in s.value for s in at.success)

    at.switch_page("app_pages/assessment.py").run()
    btn = next(b for b in at.button if b.label in ("Get my assessment", "Update my assessment"))
    assert not btn.disabled
    btn.click().run()
    assert not at.exception
    assert any("What this means" in m.value for m in at.markdown)

    # what-if: change activity, nothing new saved
    at.selectbox(key="wi_faf").select_index(3).run()
    assert not at.exception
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

    # assessment shows habits (healthy) beside measured status (obese): 'right direction'
    at.switch_page("app_pages/assessment.py").run()
    next(b for b in at.button if b.label in ("Get my assessment", "Update my assessment")).click().run()
    assert not at.exception
    body = " ".join(m.value for m in at.markdown)
    assert "Your habits most resemble" in body and "Where you are now" in body
    assert any("Heading in the right direction" in x.value for x in at.success)

    # under-20 users: page switched off
    s.save_profile({**answers, "age": 17})
    at.switch_page("app_pages/weight.py").run()
    assert not at.exception and any("available from age 20" in i.value for i in at.info)
