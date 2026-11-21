import sys
from pathlib import Path

import pytest


# Add the project root so tests can import application modules.
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


@pytest.fixture(scope="session")
def bundle():
    import inference
    return inference.load_model(ROOT / "models" / "binary_research_model.pkl")


# Create a temporary SQLite database for each test.
@pytest.fixture
def example_answers():
    # A hand-written person: 23-year-old woman, family history yes, ...
    return {"age": 23, "gender": 0, "family_history": 1, "favc": 1, "fcvc": 2, "ncp": 3,
            "caec": 1, "smoke": 0, "ch2o": 2, "scc": 0, "calc": 1, "mtrans": 3,
            "tue": 1, "faf": 1}


@pytest.fixture
def engine(tmp_path):
    import storage
    e = storage.make_engine(f"sqlite:///{tmp_path / 'test.db'}")
    storage.init_db(e)
    return e
