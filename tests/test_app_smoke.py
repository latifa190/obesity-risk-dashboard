"""End-to-end smoke test of the Streamlit app with developer login and SQLite."""
import os

import pytest
from streamlit.testing.v1 import AppTest

from conftest import ROOT


@pytest.fixture
def app(tmp_path):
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

    at.switch_page("pages/profile.py").run()
    assert not at.exception
    sb = at.selectbox
    at.number_input[0].set_value(23)
    for box in sb:
        box.select_index(1)
    at.button[-1].click().run()                     # Save profile
    assert not at.exception
    assert any("Profile saved" in s.value for s in at.success)

    at.switch_page("pages/assessment.py").run()
    btn = next(b for b in at.button if b.label == "Update assessment")
    assert not btn.disabled
    btn.click().run()
    assert not at.exception
    assert any(m.label == "Most likely category" for m in at.metric)

    # what-if: change activity, nothing new saved
    at.selectbox(key="wi_faf").select_index(3).run()
    assert not at.exception
    at.switch_page("pages/history.py").run()
    assert not at.exception
    assert len(at.dataframe) == 1 and len(at.dataframe[0].value) == 1
