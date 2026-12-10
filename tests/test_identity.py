from fastapi.testclient import TestClient

from api import create_app
from config import Settings
from database import get_user, initialize
from engines.identity import QUESTIONS
from schemas.identity import Category


def test_onboarding_can_skip_and_preserves_manual_edit(tmp_path):
    app = create_app(Settings(twin_data_dir=tmp_path))

    with TestClient(app) as client:
        assert set(QUESTIONS) == set(Category)
        assert client.get("/identity").json() == []
        assert client.get("/identity/onboarding").json()["category"] == "background"

        skipped = client.get(
            "/identity/onboarding",
            params=[("skip", "background"), ("skip", "interests")],
        )
        assert skipped.json()["category"] == "values"

        answer = client.post(
            "/identity/onboarding/background",
            json={"value": "  Grew up near the coast.  "},
        )
        assert answer.status_code == 201
        first = answer.json()
        assert first["value"] == "Grew up near the coast."
        assert first["source"] == "user_onboarding"
        assert first["confirmation_status"] == "confirmed"
        assert first["is_explicit"] is True
        assert first["confidence"] == 1.0
        assert client.get("/identity/onboarding").json()["category"] == "interests"

        edit = client.put("/identity/background", json={"value": "Grew up near the sea."})
        assert edit.status_code == 200
        updated = edit.json()
        assert updated["source"] == "user_manual"
        assert updated["created_at"] == first["created_at"]
        assert updated["updated_at"] >= first["updated_at"]

        stale = client.post(
            "/identity/onboarding/background", json={"value": "Stale answer"}
        )
        assert stale.status_code == 409
        assert client.get("/identity").json() == [updated]


def test_identity_adds_to_existing_database_and_survives_restart(tmp_path):
    db = tmp_path / "twin.sqlite3"
    initialize(db)
    existing_user = get_user(db)
    settings = Settings(twin_data_dir=tmp_path)

    with TestClient(create_app(settings)) as client:
        record = client.put("/identity/values", json={"value": "Reliability"}).json()
        assert record["category"] == "values"

    with TestClient(create_app(settings)) as client:
        assert client.get("/identity").json() == [record]
        assert get_user(db) == existing_user


def test_identity_rejects_unsupported_category_invalid_values_and_provenance(tmp_path):
    with TestClient(create_app(Settings(twin_data_dir=tmp_path))) as client:
        assert client.put("/identity/not_a_category", json={"value": "x"}).status_code == 422
        assert client.put("/identity/beliefs", json={"value": "   "}).status_code == 422
        assert client.put("/identity/beliefs", json={"value": "x" * 4001}).status_code == 422
        assert client.put(
            "/identity/beliefs", json={"value": "x", "source": "ai_inference"}
        ).status_code == 422
        assert client.get("/identity").json() == []