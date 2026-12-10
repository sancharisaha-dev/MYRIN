from fastapi.testclient import TestClient

from api import create_app
from config import Settings


def test_dashboard_counts_only_current_memories_and_tracks_activity(tmp_path):
    with TestClient(create_app(Settings(twin_data_dir=tmp_path))) as client:
        before = client.get("/dashboard").json()
        assert before["totals"] == {
            "identity": 0,
            "memories": 0,
            "memory_review": 0,
            "decisions": 0,
            "learning": 0,
            "samples": 0,
        }
        assert before["recent"] == []

        assert client.put("/identity/values", json={"value": "Finish useful work."}).is_success
        assert client.post("/memories", json={"content": "I use short milestones."}).is_success
        assert client.post("/memories", json={
            "content": "An old goal",
            "valid_until": "2000-01-01",
        }).is_success

        archived = client.post("/memories", json={"content": "An archived idea."}).json()["id"]
        assert client.patch(f"/memories/{archived}/archived").is_success

        key = client.post("/conversations", json={"title": "Reflection"}).json()["id"]
        turn = client.post(f"/conversations/{key}/turns", json={
            "content": "I prefer working in quiet rooms.",
        }).json()["id"]
        assert client.post(f"/learning/analyze/{turn}").json()["added"] == 1

        assert client.post("/decisions", json={
            "situation": "A project had an approaching deadline.",
            "options": ["Cut scope", "Continue"],
            "selected_option": "Cut scope",
            "reasons": "The smaller version fit the time available.",
        }).is_success

        assert client.post("/personality/academic/samples", json={
            "title": "Sample",
            "text": "Could we discuss the deadline? Thank you.",
        }).is_success

        result = client.get("/dashboard")
        assert result.status_code == 200
        data = result.json()
        assert data["identity"] == [{"category": "values", "value": "Finish useful work."}]
        assert data["totals"] == {
            "identity": 1,
            "memories": 1,
            "memory_review": 1,
            "decisions": 1,
            "learning": 1,
            "samples": 1,
        }
        assert any(event["action"] == "archived" for event in data["recent"])
        assert len(data["activity"]) == 7
        assert sum(day["count"] for day in data["activity"]) == 6