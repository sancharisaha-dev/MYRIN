import json

import pytest
from fastapi.testclient import TestClient

from api import create_app
from config import Settings
from services.retrieval import MemoryIndex


def sample(client, context, text):
    return client.post(f"/personality/{context}/samples", json={
        "title": "Example", "text": text,
    })


def test_audience_profiles_and_deletion_survive_restart(tmp_path):
    settings = Settings(twin_data_dir=tmp_path)

    with TestClient(create_app(settings)) as client:
        first = sample(client, "academic", "Dear Professor, please confirm the project deadline.")
        assert first.status_code == 201
        assert sample(
            client, "academic", " dear professor, PLEASE confirm the project deadline. "
        ).status_code == 409
        assert sample(
            client, "academic", "Would you confirm the deadline for this project?"
        ).is_success
        assert sample(client, "friends", "Hey, let's meet later! Haha.").is_success
        assert client.put(
            "/personality/academic/notes", json={"notes": "Get to the point and thank the reader."}
        ).status_code == 204

    with TestClient(create_app(settings)) as client:
        academic = client.get("/personality/academic/style").json()
        friends = client.get("/personality/friends/style").json()

        assert academic["sample_count"] == 2
        assert "deadline" in academic["recurring_words"]
        assert academic["signal_samples"]["formal_openings"] == 1
        assert academic["notes"].startswith("Get to the point")
        assert friends["sample_count"] == 1
        assert friends["signal_samples"]["playful_markers"] == 1
        assert friends["notes"] == ""

        key = first.json()["id"]
        assert client.delete(f"/personality/friends/samples/{key}").status_code == 404
        assert client.delete(f"/personality/academic/samples/{key}").status_code == 204
        assert client.get("/personality/academic/style").json()["recurring_words"] == []


def test_hosted_draft_needs_consent_and_controls_sample_excerpts(tmp_path):
    seen = []

    class Provider:
        def complete(self, prompt, **kwargs):
            seen.append(json.loads(prompt))
            return "Could you share the project status? Thanks."

    settings = Settings(
        twin_data_dir=tmp_path, twin_llm_base_url="https://api.groq.com/openai/v1"
    )
    with TestClient(create_app(settings, Provider())) as client:
        assert sample(
            client, "professional", "Dear Morgan, please confirm the Apollo budget."
        ).is_success
        assert sample(client, "family", "Family-only example.").is_success

        data = {
            "context": "professional",
            "message": "Ask for a project update.",
            "history": [{"request": "Earlier wording", "reply": "Earlier draft"}],
        }
        assert client.post("/personality/draft", json=data).status_code == 403
        assert not seen

        base = client.post("/personality/draft", json=dict(data, send_to_provider=True))
        assert base.status_code == 200
        assert base.json()["sample_count"] == 1
        assert base.json()["used_examples"] is False
        assert "Morgan" not in json.dumps(seen[-1])
        assert seen[-1]["earlier_exchanges"][0]["reply"] == "Earlier draft"

        opt_in = client.post("/personality/draft", json=dict(
            data, send_to_provider=True, include_examples=True
        ))
        assert opt_in.json()["used_examples"] is True
        assert seen[-1]["style"]["sample_excerpts"] == [
            "Dear Morgan, please confirm the Apollo budget."
        ]
        assert "Family-only" not in json.dumps(seen[-1])


def test_loopback_draft_can_use_general_audience_guidance(tmp_path):
    class Provider:
        def complete(self, prompt, **kwargs):
            assert json.loads(prompt)["style"]["context"] == "family"
            return "Could we talk this weekend?"

    settings = Settings(twin_data_dir=tmp_path, twin_llm_base_url="http://127.0.0.1:9000/v1")
    with TestClient(create_app(settings, Provider())) as client:
        response = client.post("/personality/draft", json={
            "context": "family", "message": "Ask for a call this weekend."
        })
        assert response.status_code == 200
        assert response.json()["sample_count"] == 0
        assert response.json()["has_notes"] is False


@pytest.mark.parametrize("mode", ["say", "think"])
def test_mirror_uses_style_only_for_say_mode(tmp_path, monkeypatch, mode):
    class Offline:
        def encode(self, texts):
            raise OSError("No embedding model in this test")

    class Provider:
        def complete(self, prompt, **kwargs):
            data = json.loads(prompt)
            assert "Preserve any conditions" in kwargs["system"]
            assert {item["kind"] for item in data["records"]} == {"identity"}

            if mode == "say":
                assert data["style"]["context"] == "academic"
                assert data["style"]["declared_style_notes"] == "Ask clearly and thank the reader."
            else:
                assert "style" not in data

            return json.dumps({
                "situation_type": "work_or_study",
                "perspective": "You might value clarity.",
                "likely_response": "Could we discuss the project scope?",
                "basis": "The profile identifies clarity as a value.",
                "citation_ids": [data["records"][0]["citation"]],
                "missing_information": [],
                "follow_up": None,
                "material_uncertainty": False,
            })

    monkeypatch.setattr(MemoryIndex, "encoder", property(lambda self: Offline()))
    settings = Settings(twin_data_dir=tmp_path, twin_llm_base_url="http://127.0.0.1:9000/v1")
    with TestClient(create_app(settings, Provider())) as client:
        assert client.put("/identity/values", json={
            "value": "I value clarity in project discussions."
        }).is_success
        assert client.put(
            "/personality/academic/notes", json={"notes": "Ask clearly and thank the reader."}
        ).is_success

        result = client.post("/mirror", json={
            "mode": mode,
            "scenario": "How would I discuss the scope of the project?",
            "style_context": "academic",
            "include_style_examples": True,
        })
        assert result.status_code == 200
        assert result.json()["status"] == "prediction"
        assert result.json()["evidence"][0]["id"] == "identity:values"


def test_repeated_writing_sample_is_retried_without_excerpts(tmp_path):
    example = "Can we review the draft tomorrow? Thank you."
    seen = []

    class Provider:
        def complete(self, prompt, **kwargs):
            style = json.loads(prompt)["style"]
            seen.append(style.get("sample_excerpts"))
            if style.get("sample_excerpts"):
                return example
            return "Could you share your outline? Thanks."

    settings = Settings(twin_data_dir=tmp_path, twin_llm_base_url="http://127.0.0.1:9000/v1")
    with TestClient(create_app(settings, Provider())) as client:
        assert sample(client, "academic", example).is_success
        result = client.post("/personality/draft", json={
            "context": "academic", "message": "Ask for the outline.", "include_examples": True,
        })

    assert result.status_code == 200
    assert result.json()["reply"] == "Could you share your outline? Thanks."
    assert result.json()["retried_without_examples"] is True
    assert seen == [[example], None]


def test_mirror_say_rejects_a_copied_example(tmp_path, monkeypatch):
    example = "Can we review the draft tomorrow? Thank you."

    class Offline:
        def encode(self, texts):
            raise OSError("No embedding model in this test")

    class Provider:
        def complete(self, prompt, **kwargs):
            data = json.loads(prompt)
            return json.dumps({
                "situation_type": "work_or_study",
                "perspective": "You might ask directly.",
                "likely_response": example,
                "basis": "The profile identifies clarity as a value.",
                "citation_ids": [data["records"][0]["citation"]],
                "missing_information": [],
                "follow_up": None,
                "material_uncertainty": False,
            })

    monkeypatch.setattr(MemoryIndex, "encoder", property(lambda self: Offline()))
    settings = Settings(twin_data_dir=tmp_path, twin_llm_base_url="http://127.0.0.1:9000/v1")
    with TestClient(create_app(settings, Provider())) as client:
        assert client.put(
            "/identity/values", json={"value": "I value clarity on project scope."}
        ).is_success
        assert sample(client, "academic", example).is_success

        result = client.post("/mirror", json={
            "mode": "say",
            "scenario": "How would I discuss the scope of the project?",
            "style_context": "academic",
            "include_style_examples": True,
        })
        assert result.status_code == 502
        assert "repeated a writing sample" in result.json()["detail"]