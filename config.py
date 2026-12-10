from pathlib import Path

from pydantic import AnyHttpUrl, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    groq_api_key: SecretStr = SecretStr("")
    twin_llm_model: str = ""
    twin_llm_json_mode: bool = True
    twin_llm_base_url: AnyHttpUrl = AnyHttpUrl("https://api.groq.com/openai/v1")
    twin_data_dir: Path = Path("data")
    twin_embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"

    @property
    def llm_host(self) -> str:
        return (self.twin_llm_base_url.host or "").strip("[]").casefold()

    @property
    def llm_requires_consent(self) -> bool:
        return self.llm_host not in {"localhost", "127.0.0.1", "::1"}

    @property
    def llm_configured(self) -> bool:
        requires_key = self.llm_host == "api.groq.com"
        has_key = bool(self.groq_api_key.get_secret_value().strip())
        return bool(self.twin_llm_model.strip()) and (has_key or not requires_key)