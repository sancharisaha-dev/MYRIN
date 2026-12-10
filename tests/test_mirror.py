import json
from datetime import date, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from api import create_app
from config import Settings
from llm import OpenAICompatibleLLM
from schemas.mirror import Mode
from services.retrieval import MemoryIndex


class OfflineEncoder:
    def encode(self, texts):
        raise OSError("Model unavailable in this test")


@pytest.fixture
def keyword_only(monkeypatch):
    monkeypatch.setattr(MemoryIndex, "encoder", property(lambda self: OfflineEncoder()))


def settings(tmp_path):
    return Settings(
        twin_data_dir=tmp_path,
        twin_llm_model="test-model",
        groq_api_key="test-key",
        twin_llm_base_url="https://api.groq.com/openai/v1",
        twin_llm_json_mode=True,
    )


def fixture_records(client):
    assert client.put("/identity/values", json={"value": "Project completion matters."}).is_success
    assert client.post("/memories", json={
        "content": "I prefer a smaller project I can finish.", "kind": "preference",
    }).is_success
    assert client.post("/memories", json={
        "content": "I usually cancel the project.",
        "valid_until": (date.today() - timedelta(days=2)).isoformat(),
    }).is_success

    conversation = client.post("/conversations", json={"title": "Example"}).json()["id"]
    assert client.post(f"/conversations/{conversation}/turns", json={
        "content": "I prefer to abandon a project after one day.",
    }).is_success

    assert client.post("/decisions", json={
        "situation": "A project had too much scope.",
        "options": ["Trim scope", "Keep all features"],
        "selected_option": "Trim scope",
        "reasons": "A smaller project could finish on time.",
        "priorities": ["Finish on time"],
        "emotional_factors": "I felt relieved.",
    }).is_success


@pytest.mark.parametrize("mode", list(Mode))
def test_all_modes_send_only_eligible_evidence_and_return_real_citations(
    tmp_path, keyword_only, mode,
):
    config = settings(tmp_path)

    def dispatch(request):
        body = json.loads(request.content)
        assert body["response_format"] == {"type": "json_object"}
        assert body["max_completion_tokens"] == 1000
        assert body["messages"][0]["role"] == "system"

        prompt = json.loads(body["messages"][1]["content"])
        assert prompt["mode"] == mode.value
        records = {record["kind"]: record for record in prompt["records"]}

        assert {"memory", "decision", "identity"} == set(records)
        assert "cancel" not in records["memory"]["excerpt"]
        assert "abandon" not in records["memory"]["excerpt"]
        assert "I felt relieved" in records["decision"]["excerpt"]

        result = {
            "situation_type": "work_or_study",
            "perspective": "null" if mode == Mode.THINK else "You might focus on finishing.",
            "likely_response": "You might trim the scope.",
            "basis": "Finishing is a stated value and previously influenced a scope choice.",
            "citation_ids": [record["citation"] for record in records.values()],
            "missing_information": [],
            "follow_up": None,
            "material_uncertainty": False,
        }
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(result)}}]})

    with httpx.Client(transport=httpx.MockTransport(dispatch)) as http:
        with TestClient(create_app(config, OpenAICompatibleLLM(config, http))) as client:
            fixture_records(client)
            result = client.post("/mirror", json={
                "mode": mode.value,
                "scenario": "My project might miss its deadline. How should I handle it?",
                "send_to_provider": True,
            })

    assert result.status_code == 200, result.text
    body = result.json()
    assert body["status"] == "prediction"
    assert body["confidence"] == "moderate"
    if mode == Mode.THINK:
        assert body["perspective"] == body["likely_response"]

    assert {entry["kind"] for entry in body["evidence"]} == {"memory", "decision", "identity"}
    assert "Finish on time" in body["values_and_priorities"]
    assert body["retrieval_note"]


def test_empty_evidence_and_hosted_consent_do_not_call_provider(tmp_path, keyword_only):
    class NeverCalled:
        def complete(self, *args, **kwargs):
            pytest.fail("No evidence or permission for generation")

    with TestClient(create_app(settings(tmp_path), NeverCalled())) as client:
        payload = {"mode": "think", "scenario": "I am considering a course project."}
        empty = client.post("/mirror", json=payload)

        assert empty.status_code == 200
        assert empty.json()["status"] == "insufficient_evidence"
        assert empty.json()["follow_up"]
        assert client.put("/identity/values", json={"value": "I finish projects."}).is_success
        assert client.post("/mirror", json=payload).status_code == 403


def test_unknown_citations_are_rejected(tmp_path, keyword_only):
    class BadCitation:
        def complete(self, *args, **kwargs):
            return json.dumps({
                "situation_type": "work_or_study",
                "perspective": "A prediction.",
                "likely_response": "A response.",
                "basis": "An explanation.",
                "citation_ids": ["memory:invented"],
                "missing_information": [],
                "follow_up": None,
                "material_uncertainty": False,
            })

    with TestClient(create_app(settings(tmp_path), BadCitation())) as client:
        assert client.put("/identity/values", json={"value": "I finish projects."}).is_success
        result = client.post("/mirror", json={
            "mode": "do",
            "scenario": "Will I finish my project?",
            "send_to_provider": True,
        })
        assert result.status_code == 502
        assert "not retrieved" in result.json()["detail"]


def test_model_can_abstain_even_when_records_exist(tmp_path, keyword_only):
    class Cautious:
        def complete(self, *args, **kwargs):
            return json.dumps({
                "situation_type": "work_or_study",
                "perspective": "null",
                "likely_response": None,
                "basis": None,
                "citation_ids": [],
                "missing_information": ["Project deadline"],
                "follow_up": "How much time do you have?",
                "material_uncertainty": True,
            })

    with TestClient(create_app(settings(tmp_path), Cautious())) as client:
        assert client.put("/identity/values", json={"value": "I finish projects."}).is_success
        result = client.post("/mirror", json={
            "mode": "do",
            "scenario": "Will I finish my project?",
            "send_to_provider": True,
        })

        assert result.status_code == 200
        body = result.json()
        assert body["status"] == "insufficient_evidence"
        assert body["likely_response"] is None
        assert body["follow_up"] == "How much time do you have?"


def test_relevant_decision_pattern_includes_user_correction(tmp_path, keyword_only):
    class PatternProvider:
        def complete(self, prompt, **kwargs):
            records = json.loads(prompt)["records"]
            pattern = next(item for item in records if item["kind"] == "pattern")
            assert "I reduce project risk near deadlines." in pattern["excerpt"]
            assert "3 of 3 tagged decisions" in pattern["excerpt"]

            return json.dumps({
                "situation_type": "work_or_study",
                "perspective": "You might manage the risk.",
                "likely_response": "You might trim scope.",
                "basis": "You reduced risk near deadlines.",
                "citation_ids": [pattern["citation"]],
                "missing_information": [],
                "follow_up": None,
                "material_uncertainty": False,
            })

    with TestClient(create_app(settings(tmp_path), PatternProvider())) as client:
        for name in ("course", "lab", "team"):
            assert client.post("/decisions", json={
                "situation": f"The {name} project had too much scope.",
                "options": ["Trim scope", "Keep scope"],
                "selected_option": "Trim scope",
                "reasons": "The project deadline was close.",
                "signals": {"risk": "left"},
            }).is_success

        assert client.put("/decisions/patterns/risk/correction", json={
            "note": "I reduce project risk near deadlines.",
        }).is_success

        result = client.post("/mirror", json={
            "mode": "do",
            "scenario": "My project deadline is near.",
            "send_to_provider": True,
        })
        assert result.status_code == 200
        assert result.json()["confidence"] == "low"
        assert result.json()["evidence"][0]["kind"] == "pattern"