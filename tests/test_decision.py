from fastapi.testclient import TestClient

from api import create_app
from config import Settings


def decision(situation="Course project", side="right"):
    return {
        "situation": situation,
        "options": ["Finish a smaller version", "Keep all features"],
        "selected_option": "finish a smaller version",
        "reasons": "I could finish a useful version by the deadline.",
        "priorities": ["Finish on time", "  finish on time "],
        "tradeoffs": ["Reduced scope for completion"],
        "risk_considerations": "The original scope might miss the deadline.",
        "emotional_factors": "I felt relieved when the work felt achievable.",
        "outcome": "I submitted the small version.",
        "lessons_learned": "Pick a small milestone first.",
        "signals": {"risk": side},
    }


def risk_pattern(client):
    report = client.get("/decisions/patterns").json()
    return next(item for item in report["patterns"] if item["axis"] == "risk")


def test_journal_validation_duplicate_detection_and_restart(tmp_path):
    settings = Settings(twin_data_dir=tmp_path)
    with TestClient(create_app(settings)) as client:
        item = decision()
        assert client.post(
            "/decisions", json=dict(item, options=["Same", " same "])
        ).status_code == 422
        assert client.post(
            "/decisions", json=dict(item, selected_option="An unlisted option")
        ).status_code == 422

        created = client.post("/decisions", json=item)
        assert created.status_code == 201
        key = created.json()["id"]

        duplicate = dict(item, options=list(reversed(item["options"])), reasons="Reworded")
        assert client.post("/decisions", json=duplicate).status_code == 409

    with TestClient(create_app(settings)) as client:
        first = client.get("/decisions").json()[0]
        assert first["selected_option"] == "Finish a smaller version"
        assert first["emotional_factors"] == item["emotional_factors"]
        assert client.put(
            f"/decisions/{key}", json=dict(item, outcome="I submitted it a day early.")
        ).status_code == 204

        edited = client.get("/decisions").json()[0]
        assert edited["created_at"] == first["created_at"]
        assert edited["outcome"] == "I submitted it a day early."


def test_patterns_use_multiple_records_and_retain_opposing_evidence(tmp_path):
    with TestClient(create_app(Settings(twin_data_dir=tmp_path))) as client:
        first = client.post("/decisions", json=decision("Course project", "left")).json()["id"]
        assert risk_pattern(client)["status"] == "insufficient"
        second = client.post("/decisions", json=decision("Team project", "left")).json()["id"]
        assert risk_pattern(client)["tendency"] is None
        third = client.post("/decisions", json=decision("Personal project", "right")).json()["id"]

        pattern = risk_pattern(client)
        assert pattern["status"] == "emerging"
        assert pattern["tendency"] == "left"
        assert pattern["counts"] == {"left": 2, "right": 1, "balanced": 0}
        assert {item["decision_id"] for item in pattern["evidence"]} == {first, second, third}

        report = client.get("/decisions/patterns").json()
        assert len(report["recurring_priorities"]) == 1
        assert len(report["recurring_priorities"][0]["decision_ids"]) == 3
        assert len(report["recurring_tradeoffs"][0]["decision_ids"]) == 3

        fourth = client.post("/decisions", json=decision("New project", "balanced")).json()["id"]
        assert risk_pattern(client)["status"] == "mixed"
        assert client.delete(f"/decisions/{fourth}").status_code == 204
        assert client.delete(f"/decisions/{second}").status_code == 204
        assert risk_pattern(client)["status"] == "insufficient"


def test_pattern_correction_persists_without_altering_journal(tmp_path):
    settings = Settings(twin_data_dir=tmp_path)
    path = "/decisions/patterns/risk/correction"
    note = "I reduce risk near deadlines and accept more when I have time to experiment."

    with TestClient(create_app(settings)) as client:
        client.post("/decisions", json=decision(side="left"))
        assert client.put(path, json={"note": "  "}).status_code == 422
        assert client.put(path, json={"note": note}).status_code == 204

    with TestClient(create_app(settings)) as client:
        pattern = risk_pattern(client)
        assert pattern["correction"] == note
        assert pattern["status"] == "insufficient"
        assert pattern["counts"]["left"] == 1
        assert client.delete(path).status_code == 204
        assert risk_pattern(client)["correction"] is None