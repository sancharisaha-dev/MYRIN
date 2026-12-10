import httpx
import pytest
from fastapi.testclient import TestClient

from api import create_app
from config import Settings
from llm import OpenAICompatibleLLM


def test_status_survives_restart(tmp_path):
    settings = Settings(twin_data_dir=tmp_path, twin_llm_model="")

    with TestClient(create_app(settings)) as client:
        initial = client.get("/health").json()
        assert initial["user_id"] == "local-user"
        assert client.post("/provider/test").status_code == 503

    with TestClient(create_app(settings)) as client:
        assert client.get("/health").json() == initial


@pytest.mark.parametrize("status, expected", [(200, 200), (429, 429), (404, 502)])
def test_provider_contract(tmp_path, status, expected):
    settings = Settings(
        twin_data_dir=tmp_path,
        twin_llm_model="test-model",
        twin_llm_base_url="https://api.groq.com/openai/v1",
        groq_api_key="test-key",
    )

    def handle(request):
        assert request.url.path == "/openai/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer test-key"
        return httpx.Response(
            status, json={"choices": [{"message": {"content": "Provider ready."}}]}
        )

    with httpx.Client(transport=httpx.MockTransport(handle)) as transport:
        llm = OpenAICompatibleLLM(settings, transport)
        with TestClient(create_app(settings, llm)) as client:
            response = client.post("/provider/test")

    assert response.status_code == expected
    if expected == 200:
        assert response.json() == {"text": "Provider ready."}