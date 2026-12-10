from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from api import create_app
from config import Settings
from database import initialize
from engines.memory import MemoryEngine
from schemas.memory import MemoryInput
from services.retrieval import MemoryIndex


def test_conversation_candidates_survive_restart_and_require_confirmation(tmp_path):
    settings = Settings(twin_data_dir=tmp_path)

    with TestClient(create_app(settings)) as client:
        create = client.post("/conversations", json={"title": "Project journal"})
        assert create.status_code == 201
        key = create.json()["id"]
        turns = f"/conversations/{key}/turns"

        for count in (2, 0):
            answer = client.post(
                turns, json={"content": "I prefer quiet rooms. I decided to study tonight."}
            )
            assert answer.status_code == 201
            assert answer.json()["candidates_created"] == count

    with TestClient(create_app(settings)) as client:
        assert len(client.get(turns).json()) == 2
        assert client.get("/memories?status=confirmed").json() == []

        result = client.get("/memories?status=pending&kind=preference&keyword=quiet").json()
        assert len(result) == 1
        item = result[0]
        assert item["conversation_id"] == key
        assert item["is_explicit"] and item["confidence"] < 1

        assert client.patch(f"/memories/{item['id']}/confirmed").status_code == 204
        assert len(client.get("/memories?status=confirmed").json()) == 1
        assert client.delete(f"/conversations/{key}").status_code == 204
        assert client.get(turns).status_code == 404
        assert client.get("/memories").json() == []


def test_conflicts_duplicates_edits_archive_and_deletion(tmp_path):
    with TestClient(create_app(Settings(twin_data_dir=tmp_path))) as client:
        first = {
            "content": "I prefer studying alone.",
            "kind": "preference",
            "topic": "Study style",
        }
        second = dict(first, content="I prefer studying in groups.")
        key = client.post("/memories", json=first).json()["id"]
        other = client.post("/memories", json=second).json()["id"]
        assert client.post("/memories", json=first).status_code == 409

        records = {item["id"]: item for item in client.get("/memories").json()}
        assert records[key]["possible_conflict_ids"] == [other]

        path = f"/memories/{key}"
        assert client.put(path, json=second).status_code == 409
        assert client.get(f"{path}/history").json() == []
        edit = dict(first, content="I prefer studying alone for exams.")
        assert client.put(path, json=edit).status_code == 204
        assert client.patch(f"{path}/archived").status_code == 204
        assert [item["id"] for item in client.get("/memories?status=archived").json()] == [key]
        assert client.get(f"{path}/history").json()[-1]["content"] == first["content"]
        assert client.delete(path).status_code == 204
        assert client.get(f"{path}/history").status_code == 404


def test_chroma_recall_respects_validity_filters_and_deletion(tmp_path):
    pytest.importorskip("chromadb")

    class TestEmbedder:
        def encode(self, texts):
            return [[1.0, 0.0] if "cycle" in text else [0.0, 1.0] for text in texts]

    db = tmp_path / "twin.sqlite3"
    initialize(db)
    model = MemoryIndex(tmp_path / "chroma", "fixture", TestEmbedder())
    engine = MemoryEngine(db, model)
    engine.initialize()

    expired = date.today() - timedelta(days=2)
    engine.add_memory(MemoryInput(content="cycle plan expired", valid_until=expired))
    engine.add_memory(MemoryInput(content="cooking lunch", kind="preference"))
    valid = engine.add_memory(MemoryInput(content="cycle on the weekend", kind="preference"))

    results = engine.list_memories(kind="preference", query="cycle")
    assert [row["id"] for row in results] == [valid]

    engine.revise(valid, item=MemoryInput(content="cook on the weekend", kind="preference"))
    assert engine.list_memories(query="cycle") == []
    engine.list_memories(query="cook")
    engine.delete(valid)
    assert valid not in model.client.get_collection(model.name).get(include=[])["ids"]