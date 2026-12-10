import json

from fastapi.testclient import TestClient

from api import create_app
from config import Settings
from services.retrieval import MemoryIndex


def test_scenario_catalog_covers_all_five_mirror_modes(tmp_path):
    with TestClient(create_app(Settings(twin_data_dir=tmp_path))) as client:
        scenarios = client.get("/evaluation/scenarios").json()
        assert len(scenarios) == 36
        assert len({item["id"] for item in scenarios}) == 36
        assert len({item["group"] for item in scenarios}) == 6
        assert {item["mode"] for item in scenarios} == {"do", "think", "say", "choose", "react"}
        assert all(item["audience"] for item in scenarios if item["mode"] == "say")


def test_six_engines_feed_a_blind_evaluation_and_review_survives_restart(tmp_path, monkeypatch):
    class OfflineEncoder:
        def encode(self, texts):
            raise OSError("Use keyword matching for this test.")

    monkeypatch.setattr(MemoryIndex, "encoder", property(lambda self: OfflineEncoder()))

    answer = "My private evaluation answer: ask for priorities first, then suggest a smaller scope."
    calls = []

    class Provider:
        def complete(self, prompt, **kwargs):
            calls.append(prompt)
            assert answer not in prompt
            data = json.loads(prompt)
            records = {item["kind"]: item for item in data["records"]}
            assert {"identity", "memory", "decision"} <= records.keys()
            assert "group projects" in records["memory"]["excerpt"]
            assert "independently" not in prompt
            assert data["style"]["declared_style_notes"] == "Ask directly and thank the reader."

            return json.dumps({
                "situation_type": "work_or_study",
                "perspective": "You might focus on aligning the team on priorities.",
                "likely_response": "Could we agree on what to prioritize? Thanks.",
                "basis": "Your records value clarity in group projects.",
                "citation_ids": [item["citation"] for item in records.values()],
                "missing_information": [],
                "follow_up": None,
                "material_uncertainty": False,
            })

    settings = Settings(
        twin_data_dir=tmp_path,
        twin_llm_model="fixture",
        twin_llm_base_url="https://api.groq.com/openai/v1",
    )

    with TestClient(create_app(settings, Provider())) as client:
        assert client.put("/identity/values", json={
            "value": "I value clear priorities when working on a project."
        }).is_success
        old = client.post("/memories", json={
            "content": "I prefer working independently on a project.",
            "kind": "preference",
        }).json()["id"]
        conversation = client.post("/conversations", json={"title": "Team reflection"}).json()["id"]
        turn = client.post(f"/conversations/{conversation}/turns", json={
            "content": "I used to prefer working independently, but now I enjoy group projects with clear priorities.",
        }).json()["id"]

        assert client.post(f"/learning/analyze/{turn}").json() == {"added": 1}
        proposal = client.get("/learning/proposals").json()[0]
        assert client.post(f"/learning/proposals/{proposal['id']}/approve", json={
            "content": proposal["payload"]["content"],
            "kind": "preference",
            "archive_versions": {old: client.get("/memories").json()[0]["updated_at"]},
        }).status_code == 204

        assert client.post("/decisions", json={
            "situation": "The project had delayed features and a teammate asked for priorities.",
            "options": ["Agree on priorities", "Keep all features"],
            "selected_option": "Agree on priorities",
            "reasons": "The delayed work needed a clear plan.",
        }).is_success
        assert client.put("/personality/professional/notes", json={
            "notes": "Ask directly and thank the reader.",
        }).is_success

        trial = client.post("/evaluation/trials", json={
            "scenario_id": "style-04", "answer": answer,
        })
        assert trial.status_code == 201
        assert trial.json()["prediction"] is None

        path = f"/evaluation/trials/{trial.json()['id']}"
        assert client.post(path + "/predict", json={}).status_code == 403
        assert not calls

        result = client.post(path + "/predict", json={"send_to_provider": True})
        assert result.status_code == 200, result.text
        assert result.json()["prediction"]["confidence"] == "moderate"
        assert result.json()["latency_ms"] >= 0

        review = {
            "agreement": "partial",
            "memory_relevance": "relevant",
            "unsupported_claim": False,
            "needs_correction": True,
        }
        assert client.put(path + "/review", json=review).is_success

    with TestClient(create_app(settings, Provider())) as client:
        assert client.post(path + "/predict", json={}).json()["review"]["agreement"] == "partial"
        assert len(calls) == 1

        report = client.get("/evaluation/summary").json()
        assert report["reviewed"] == report["partial"] == report["corrections_needed"] == 1
        assert report["memory_relevance"] == {"relevant": 1}
        assert report["unsupported_claims"] == 0
        assert report["confidence"][1] == {
            "confidence": "moderate",
            "reviewed": 1,
            "match": 0,
            "partial": 1,
            "miss": 0,
        }


def test_insufficient_evidence_and_pending_trials_are_not_scored(tmp_path):
    class NeverCalled:
        def complete(self, *args, **kwargs):
            raise AssertionError("An empty profile must abstain before generation.")

    with TestClient(create_app(Settings(twin_data_dir=tmp_path), NeverCalled())) as client:
        payload = {"scenario_id": "uncertainty-05", "answer": "I would ask for details."}
        assert client.post(
            "/evaluation/trials", json=dict(payload, scenario_id="missing")
        ).status_code == 404

        trial_id = client.post("/evaluation/trials", json=payload).json()["id"]
        pending_id = client.post("/evaluation/trials", json=payload).json()["id"]
        path = f"/evaluation/trials/{trial_id}"

        response = client.post(path + "/predict", json={})
        assert response.status_code == 200
        assert response.json()["prediction"]["status"] == "insufficient_evidence"
        assert client.put(path + "/review", json={
            "agreement": "miss",
            "memory_relevance": "not_applicable",
            "unsupported_claim": False,
            "needs_correction": False,
        }).status_code == 409

        report = client.get("/evaluation/summary").json()
        assert report["trials"] == 2
        assert report["awaiting_prediction"] == report["abstentions"] == 1
        assert report["reviewed"] == report["predictions"] == report["miss"] == 0

        assert client.delete(f"/evaluation/trials/{pending_id}").status_code == 204
        assert client.get("/evaluation/summary").json()["trials"] == 1