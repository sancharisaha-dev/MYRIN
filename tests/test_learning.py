from fastapi.testclient import TestClient

from api import create_app
from config import Settings
from services.retrieval import IndexUnavailable, MemoryIndex


def record(client, content):
    conversation = client.post("/conversations", json={"title": "Reflection"}).json()["id"]
    turn = client.post(
        f"/conversations/{conversation}/turns", json={"content": content}
    ).json()["id"]
    return conversation, turn


def analyze(client, turn):
    return client.post(f"/learning/analyze/{turn}")


def test_approval_consolidates_archives_and_keeps_audit(tmp_path):
    settings = Settings(twin_data_dir=tmp_path)
    with TestClient(create_app(settings)) as client:
        previous = "I prefer working independently."
        assert client.put("/identity/decision_preferences", json={"value": previous}).is_success
        old = client.post("/memories", json={"content": previous, "kind": "preference"}).json()["id"]
        conversation, turn = record(
            client, "I used to prefer working independently, but now I enjoy group projects."
        )

        assert analyze(client, turn).json() == {"added": 1}
        assert analyze(client, turn).json() == {"added": 0}

        proposal = client.get("/learning/proposals").json()[0]
        assert proposal["status"] == "pending"
        assert proposal["payload"]["scope"] == "possible_change"
        assert proposal["payload"]["content"] == "I enjoy group projects."
        assert client.get("/identity").json()[0]["value"] == previous

        path = f"/learning/proposals/{proposal['id']}"
        context = client.get(path + "/context").json()
        old_memory = context["related_memories"][0]
        assert old_memory["id"] == old
        assert old_memory["relation"] == "possible_conflict"

        body = {
            "content": "I enjoy group projects.",
            "kind": "preference",
            "topic": "Work style",
            "archive_versions": {old: old_memory["updated_at"]},
            "identity_category": "decision_preferences",
            "identity_version": context["identity"][0]["updated_at"],
            "pattern_axis": "reasoning",
        }
        assert client.post(path + "/approve", json=body).status_code == 204
        assert client.post(path + "/approve", json=body).status_code == 204

    with TestClient(create_app(settings)) as client:
        assert client.get("/learning/proposals").json()[0]["status"] == "approved"
        identity = client.get("/identity").json()[0]
        assert identity["source"] == "user_learning"
        assert identity["value"] == body["content"]

        current = client.get("/memories?status=confirmed").json()[0]
        assert current["conversation_id"] == conversation
        assert current["content"] == body["content"]
        assert client.get("/memories?status=archived").json()[0]["id"] == old
        assert client.get(f"/memories/{old}/history").json()[0]["content"] == previous

        audit = client.get("/learning/audit").json()
        version = next(item for item in audit if item["entity"] == "identity")
        assert version["before_value"]["value"] == previous
        assert version["after_value"]["value"] == body["content"]

        pattern = next(
            item for item in client.get("/decisions/patterns").json()["patterns"]
            if item["axis"] == "reasoning"
        )
        assert pattern["correction"] == body["content"]
        assert pattern["status"] == "insufficient"


def test_temporary_note_cannot_replace_a_standing_preference(tmp_path):
    with TestClient(create_app(Settings(twin_data_dir=tmp_path))) as client:
        conversation, turn = record(client, "I prefer quiet rooms for now.")
        assert analyze(client, turn).json() == {"added": 1}
        proposal = client.get("/learning/proposals").json()[0]
        assert proposal["payload"]["kind"] == "temporary"

        path = f"/learning/proposals/{proposal['id']}"
        body = {"content": proposal["payload"]["content"], "kind": "temporary"}

        assert client.post(
            path + "/approve", json=dict(body, identity_category="values")
        ).status_code == 422

        original = client.get("/memories?status=pending").json()[0]
        assert client.post(path + "/approve", json=body).status_code == 204

        records = client.get("/memories").json()
        assert len(records) == 1 and records[0]["id"] == original["id"]
        assert records[0]["kind"] == "temporary"

        assert client.delete(f"/conversations/{conversation}").status_code == 204
        assert client.get("/learning/proposals").json() == []
        events = client.get("/learning/audit").json()
        assert [(item["record_key"], item["action"]) for item in events] == [
            (original["id"], "deleted"),
        ]


def test_conditional_reflection_stays_together_and_dismissal_is_final(tmp_path):
    with TestClient(create_app(Settings(twin_data_dir=tmp_path))) as client:
        note = (
            "If a project can still become a strong resume piece, I'd keep working on it. "
            "If the project is uninteresting, I might abandon it."
        )
        _, turn = record(client, note)
        assert analyze(client, turn).json() == {"added": 1}

        proposal = client.get("/learning/proposals").json()[0]
        assert proposal["payload"]["content"] == note

        path = f"/learning/proposals/{proposal['id']}"
        assert client.post(path + "/dismiss").status_code == 204
        assert client.post(path + "/approve", json={"content": note}).status_code == 409
        assert client.get("/memories?status=confirmed").json() == []


def test_stale_review_and_index_failure_leave_source_records_intact(tmp_path, monkeypatch):
    with TestClient(create_app(Settings(twin_data_dir=tmp_path))) as client:
        old = client.post("/memories", json={"content": "I prefer working alone."}).json()["id"]
        _, turn = record(client, "I have started enjoying collaborative projects.")
        assert analyze(client, turn).json() == {"added": 1}

        proposal = client.get("/learning/proposals").json()[0]
        path = f"/learning/proposals/{proposal['id']}"
        old_version = client.get("/memories?status=confirmed").json()[0]["updated_at"]

        payload = {
            "content": proposal["payload"]["content"],
            "kind": "preference",
            "archive_versions": {old: "stale"},
        }
        assert client.post(path + "/approve", json=payload).status_code == 409
        payload["archive_versions"][old] = old_version

        def fail_on_archive(self, ids):
            if old in ids:
                raise IndexUnavailable("Test failure")

        monkeypatch.setattr(MemoryIndex, "invalidate", fail_on_archive)
        assert client.post(path + "/approve", json=payload).status_code == 503
        assert client.get("/learning/proposals").json()[0]["status"] == "pending"
        assert [item["id"] for item in client.get("/memories").json()] == [old]
        assert client.get(f"/memories/{old}/history").json() == []