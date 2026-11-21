"""Physician access = active patient share for the physician's email, nothing else."""
import pytest

import storage
from assessment import run_assessment


# Creates two test patients and a physician to verify access permissions.
@pytest.fixture
def setup(engine, example_answers, bundle):
    out = {}
    for uid in ("google:a", "google:b"):
        s = storage.UserStore(engine, uid)
        s.ensure_user()
        s.save_assessment(run_assessment(bundle, example_answers, "typed", 0))
        out[uid] = s
    doc = storage.PhysicianStore(engine, "google:doc", "Dr.Who@Example.com")
    return out, doc


def test_no_shares_means_no_patients(setup):
    _, doc = setup
    assert doc.list_patients() == []
    with pytest.raises(PermissionError):
        doc.get_patient_history("google:a")


def test_share_is_scoped_to_that_patient(setup):
    users, doc = setup
    users["google:a"].share_with_physician(" dr.who@example.com ", "Patient A")
    assert [p["patient_user_id"] for p in doc.list_patients()] == ["google:a"]
    assert len(doc.get_patient_history("google:a")) == 1
    with pytest.raises(PermissionError):
        doc.get_patient_history("google:b")


def test_other_physician_sees_nothing(setup, engine):
    users, _ = setup
    users["google:a"].share_with_physician("dr.who@example.com", "Patient A")
    other = storage.PhysicianStore(engine, "google:other", "other@example.com")
    assert other.list_patients() == []


def test_revoke_removes_access(setup):
    users, doc = setup
    a = users["google:a"]
    a.share_with_physician("dr.who@example.com", "Patient A")
    a.share_with_physician("dr.who@example.com", "Patient A")      # no duplicate
    shares = a.get_shares()
    assert len(shares) == 1
    users["google:b"].revoke_share(shares[0]["id"])                # B can't revoke A's share
    assert len(a.get_shares()) == 1
    a.revoke_share(shares[0]["id"])
    assert doc.list_patients() == []
    with pytest.raises(PermissionError):
        doc.get_patient_history("google:a")


def test_review_visible_to_patient_and_checked(setup):
    users, doc = setup
    users["google:a"].share_with_physician("dr.who@example.com", "Patient A")
    a_id = users["google:a"].get_latest_assessment()["id"]
    b_id = users["google:b"].get_latest_assessment()["id"]
    with pytest.raises(PermissionError):                            # B's assessment via A
        doc.add_review("google:a", b_id, "x")
    with pytest.raises(ValueError):
        doc.add_review("google:a", a_id, "x" * 501)
    doc.add_review("google:a", a_id, "Looks stable, keep it up.")
    notes = users["google:a"].get_reviews()
    assert notes[a_id][0]["note"] == "Looks stable, keep it up."
    assert users["google:b"].get_reviews() == {}


def test_delete_account_removes_shares_and_reviews(setup):
    users, doc = setup
    a = users["google:a"]
    a.share_with_physician("dr.who@example.com", "Patient A")
    doc.add_review("google:a", a.get_latest_assessment()["id"], "")
    a.delete_account()
    assert doc.list_patients() == []
    assert a.get_reviews() == {} and a.get_shares() == []


def test_invalid_email_rejected(setup):
    users, _ = setup
    with pytest.raises(ValueError):
        users["google:a"].share_with_physician("not-an-email", "A")


def test_physician_history_carries_only_model_inputs(engine, bundle, example_answers):
    """The physician view needs the four model inputs to show the likely range, but must not
    receive the patient's other habit answers (alcohol, smoking, snacking...)."""
    import storage
    from assessment import run_assessment
    pat = storage.UserStore(engine, "google:patient-x"); pat.ensure_user()
    pat.save_assessment(run_assessment(bundle, example_answers, "typed", 0))
    pat.share_with_physician("doc@example.com", "Patient X")
    doc = storage.PhysicianStore(engine, "google:doc", "doc@example.com")
    h = doc.get_patient_history("google:patient-x")[-1]
    assert set(h["profile_snapshot"]) == {"age", "gender", "family_history", "faf"}
    assert "calc" not in h["profile_snapshot"] and "smoke" not in h["profile_snapshot"]
