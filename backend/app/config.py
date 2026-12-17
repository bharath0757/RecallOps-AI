"""Server-only configuration. Never send credentials to the browser."""

import os
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass


@dataclass(frozen=True)
class Settings:
    database: str = "data/recallops.db"
    database_url: str = ""
    memory_provider: str = "demo"
    hindsight_url: str = "https://api.hindsight.vectorize.io"
    hindsight_key: str = ""
    bank: str = "recallops-live"
    demo_bank: str = "recallops-demo"
    llm_provider: str = "none"
    llm_url: str = "http://127.0.0.1:11434"
    llm_model: str = "openai/gpt-oss-120b"
    fallback_model: str = "qwen/qwen3.8-27b"
    groq_key: str = ""
    gemini_key: str = field(default="", repr=False)
    api_key: str = ""
    judge_key: str = ""
    trust_proxy: bool = False
    production: bool = False
    origins: tuple = ("http://localhost:8000", "http://127.0.0.1:8000")

    @classmethod
    def from_env(cls):
        production = os.getenv("APP_ENV") == "production" or os.getenv("VERCEL") == "1"
        provider = os.getenv("LLM_PROVIDER", "groq" if production else "none")
        settings = cls(
            database=os.getenv("DATABASE_PATH", "data/recallops.db"),
            database_url=os.getenv("DATABASE_URL", ""),
            memory_provider=os.getenv("MEMORY_PROVIDER", "hindsight" if production else "demo"),
            hindsight_url=os.getenv("HINDSIGHT_URL", cls.hindsight_url).rstrip("/"),
            hindsight_key=os.getenv("HINDSIGHT_API_KEY", ""),
            bank=os.getenv("HINDSIGHT_BANK", cls.bank),
            demo_bank=os.getenv("HINDSIGHT_BANK_DEMO", cls.demo_bank),
            llm_provider=provider,
            llm_url=os.getenv("LLM_URL", cls.llm_url).rstrip("/"),
            llm_model=os.getenv(
                "LLM_MODEL", {"ollama": "gemma4:12b", "gemini": "gemini-3.8-flash"}.get(provider, cls.llm_model)
            ),
            fallback_model=os.getenv(
                "FALLBACK_MODEL", {"gemini": "gemini-3.1-flash-lite", "ollama": ""}.get(provider, cls.fallback_model)
            ),
            groq_key=os.getenv("GROQ_API_KEY", ""),
            gemini_key=os.getenv("GEMINI_API_KEY", ""),
            api_key=os.getenv("APP_API_KEY", ""),
            judge_key=os.getenv("JUDGE_API_KEY", ""),
            trust_proxy=os.getenv("TRUST_PROXY", "false").lower() == "true",
            production=production,
            origins=tuple(
                v.strip() for v in os.getenv("ALLOWED_ORIGINS", ",".join(cls.origins)).split(",") if v.strip()
            ),
        )
        settings.validate()
        return settings

    def validate(self):
        if self.production:
            if len(self.api_key) < 32:
                raise ValueError("Production requires APP_API_KEY of at least 32 characters")
            if not self.database_url.startswith(("postgresql://", "postgres://")):
                raise ValueError("Production requires a persistent Postgres DATABASE_URL")
            if self.memory_provider != "hindsight" or self.llm_provider not in {"groq", "gemini"}:
                raise ValueError("Production requires Hindsight and Groq or Gemini")
            if not self.hindsight_key or (self.llm_provider == "groq" and not self.groq_key):
                raise ValueError("Production requires provider credentials")
        if self.judge_key and (not self.api_key or self.judge_key == self.api_key or len(self.judge_key) < 32):
            raise ValueError("JUDGE_API_KEY must be distinct, at least 32 characters, and requires APP_API_KEY")
        if not self.bank or not self.demo_bank or self.bank == self.demo_bank:
            raise ValueError("Live and demo banks must be distinct")
        if self.memory_provider not in {"demo", "hindsight"}:
            raise ValueError("MEMORY_PROVIDER must be demo or hindsight")
        if self.llm_provider not in {"none", "groq", "ollama", "gemini"}:
            raise ValueError("Unsupported LLM_PROVIDER")
        if self.llm_provider == "gemini":
            if not self.gemini_key.strip():
                raise ValueError("Gemini requires GEMINI_API_KEY")
            if not re.fullmatch(r"gemini-[a-z0-9][a-z0-9.-]{0,100}", self.llm_model):
                raise ValueError("LLM_MODEL must be a Gemini model ID (e.g. gemini-3.8-flash)")
            if (
                self.fallback_model
                and self.fallback_model != type(self).fallback_model
                and not re.fullmatch(r"gemini-[a-z0-9][a-z0-9.-]{0,100}", self.fallback_model)
            ):
                raise ValueError("FALLBACK_MODEL must be a Gemini model ID when LLM_PROVIDER=gemini")
        for value in (self.hindsight_url, self.llm_url):
            parsed = urlsplit(value)
            if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username:
                raise ValueError("Provider URL must be an HTTP(S) URL without embedded credentials")
