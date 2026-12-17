"""Server-only configuration. Never send provider credentials to the browser."""

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass


@dataclass(frozen=True)
class Settings:
    database: str = "data/recallops.db"
    memory_provider: str = "demo"
    hindsight_url: str = "http://127.0.0.1:8888"
    hindsight_key: str = ""
    bank: str = "recallops-demo"
    llm_provider: str = "none"
    llm_url: str = "http://127.0.0.1:11434"
    llm_model: str = "gemma4:12b"
    groq_key: str = ""
    api_key: str = ""
    production: bool = False
    origins: tuple = ("http://localhost:8000", "http://127.0.0.1:8000")

    @classmethod
    def from_env(cls):
        settings = cls(
            database=os.getenv("DATABASE_PATH", "data/recallops.db"),
            memory_provider=os.getenv("MEMORY_PROVIDER", "demo"),
            hindsight_url=os.getenv("HINDSIGHT_URL", "http://127.0.0.1:8888").rstrip("/"),
            hindsight_key=os.getenv("HINDSIGHT_API_KEY", ""),
            bank=os.getenv("HINDSIGHT_BANK", "recallops-demo"),
            llm_provider=os.getenv("LLM_PROVIDER", "none"),
            llm_url=os.getenv("LLM_URL", "http://127.0.0.1:11434").rstrip("/"),
            llm_model=os.getenv("LLM_MODEL", "gemma4:12b"),
            groq_key=os.getenv("GROQ_API_KEY", ""),
            api_key=os.getenv("APP_API_KEY", ""),
            production=os.getenv("APP_ENV") == "production",
            origins=tuple(os.getenv("ALLOWED_ORIGINS", "http://localhost:8000,http://127.0.0.1:8000").split(",")),
        )
        if settings.production and len(settings.api_key) < 32:
            raise ValueError("Production requires APP_API_KEY of at least 32 characters")
        if settings.memory_provider not in {"demo", "hindsight"}:
            raise ValueError("MEMORY_PROVIDER must be demo or hindsight")
        if settings.llm_provider not in {"none", "groq", "ollama"}:
            raise ValueError("Unsupported LLM_PROVIDER")
        for value in (settings.hindsight_url, settings.llm_url):
            parsed = urlsplit(value)
            if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username:
                raise ValueError("Provider URL must be an HTTP(S) URL without embedded credentials")
        Path(settings.database).parent.mkdir(parents=True, exist_ok=True)
        return settings
