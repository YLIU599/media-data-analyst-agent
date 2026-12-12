from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Media Data Analyst Agent"
    app_env: str = "dev"

    # Bangumi (live API)
    bangumi_base_url: str = "https://api.bgm.tv"
    bangumi_token: str = Field(default="", description="Optional. Public endpoints work without it.")
    bangumi_user_agent: str = "media-data-analyst-agent/2.0 (+https://github.com/YLIU599/media-data-analyst-agent)"
    bangumi_timeout_seconds: float = 30.0
    bangumi_request_pause_seconds: float = 0.2
    bangumi_page_limit: int = 4
    bangumi_per_page: int = 25
    bangumi_cache_ttl_seconds: int = 6 * 3600
    bangumi_max_concurrency: int = 4

    # LLM routing (LiteLLM model strings). Role-specific values fall back to agent_model.
    agent_model: str = "vertex_ai/gemini-3.5-flash"
    model_orchestrator: str | None = None
    model_specialist: str | None = None
    model_critic: str | None = None
    # Serves a call that is still rate limited (HTTP 429) after retries. Unset: no fallback.
    model_fallback: str | None = None
    deepseek_api_key: SecretStr | None = None  # only needed when a role or the fallback uses deepseek/...
    vertex_project: str | None = None
    vertex_location: str = "global"
    agent_timeout_seconds: float = 210.0
    critic_reserve_seconds: float = 45.0  # time kept back for the critic out of agent_timeout_seconds
    llm_num_retries: int = 3  # LiteLLM retries with backoff, e.g. on HTTP 429 from the provider

    # IMDb (lakehouse gold tables)
    imdb_backend: Literal["databricks", "duckdb", "disabled"] = "duckdb"
    imdb_fallback_to_local: bool = False
    imdb_local_gold_dir: Path = Path("data/sample/imdb_gold")
    imdb_local_backend_name: str = "duckdb-synthetic-sample"
    imdb_query_timeout_seconds: float = 30.0
    imdb_items_limit: int = 500
    databricks_server_hostname: str | None = None
    databricks_http_path: str | None = None
    databricks_token: str | None = None
    databricks_profile: str | None = None  # CLI profile for OAuth when no token is set (local use)
    databricks_catalog: str = "workspace"
    imdb_gold_schema: str = "imdb_gold"

    # Persistence
    database_url: str = "sqlite+aiosqlite:///./data/app.db"

    # Abuse and cost protection for the public demo
    rate_limit_enabled: bool = True
    rate_limit_trusted_proxy_hops: int = 1  # X-Forwarded-For entries appended by our own proxies
    rate_limit_agent_per_hour: int = 10
    rate_limit_agent_daily_global: int = 300
    rate_limit_deterministic_per_minute: int = 30

    def model_for(self, role: Literal["orchestrator", "specialist", "critic"]) -> str:
        override = {
            "orchestrator": self.model_orchestrator,
            "specialist": self.model_specialist,
            "critic": self.model_critic,
        }[role]
        return override or self.agent_model


@lru_cache
def get_settings() -> Settings:
    return Settings()
