from typing import Protocol

import httpx

from config import Settings


class ProviderError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


class LLM(Protocol):
    def complete(
        self,
        prompt: str,
        *,
        system: str | None = None,
        max_completion_tokens: int = 128,
        json_object: bool = False,
    ) -> str: ...


class OpenAICompatibleLLM:
    def __init__(self, settings: Settings, client: httpx.Client):
        self.settings = settings
        self.client = client

    def complete(
        self,
        prompt: str,
        *,
        system: str | None = None,
        max_completion_tokens: int = 128,
        json_object: bool = False,
    ) -> str:
        if not self.settings.llm_configured:
            raise ProviderError(503, "Set TWIN_LLM_MODEL and, for Groq, GROQ_API_KEY.")

        url = str(self.settings.twin_llm_base_url).rstrip("/") + "/chat/completions"
        key = self.settings.groq_api_key.get_secret_value().strip()
        headers = {"Authorization": f"Bearer {key}"} if key else {}

        messages = [{"role": "user", "content": prompt}]
        if system:
            messages.insert(0, {"role": "system", "content": system})

        payload = {
            "model": self.settings.twin_llm_model.strip(),
            "messages": messages,
            "max_completion_tokens": max_completion_tokens,
        }
        if json_object and self.settings.twin_llm_json_mode:
            payload["response_format"] = {"type": "json_object"}

        extended_request = json_object or max_completion_tokens > 128
        timeout = httpx.Timeout(90.0, connect=5.0) if extended_request else self.client.timeout
        try:
            response = self.client.post(url, headers=headers, json=payload, timeout=timeout)
        except httpx.TimeoutException as exc:
            raise ProviderError(504, "The generation provider timed out.") from exc
        except httpx.RequestError as exc:
            raise ProviderError(502, "The generation provider could not be reached.") from exc

        if response.status_code == 429:
            raise ProviderError(429, "Provider rate limit or quota reached. Try again later.")
        if response.status_code in (401, 403):
            raise ProviderError(502, "The provider rejected the credential or model access.")
        if response.status_code in (400, 404):
            raise ProviderError(502, "Check the configured model ID and provider URL.")
        if not response.is_success:
            raise ProviderError(502, "Generation failed at the provider.")

        try:
            choice = response.json()["choices"][0]
            if not isinstance(choice, dict):
                raise TypeError("Invalid completion choice.")

            if choice.get("finish_reason") == "length":
                raise ProviderError(
                    502,
                    "The model hit its output limit before finishing. "
                    "Try a shorter draft request or a different model.",
                )

            content = choice["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ProviderError(502, "The provider returned an invalid completion.") from exc
        if not isinstance(content, str) or not content.strip():
            raise ProviderError(502, "The provider returned an empty completion.")
        return content.strip()