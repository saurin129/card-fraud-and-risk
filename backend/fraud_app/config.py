from functools import lru_cache
from typing import Annotated, Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode


class Settings(BaseSettings):
    """Read from environment variables. A missing required value stops the app."""

    database_url: str
    cache_url: str
    # Addresses the web page is served from. Requests that change data must come from one.
    allowed_origins: Annotated[list[str], NoDecode]
    # "local" keeps accounts in our own database, for development. AWS uses Cognito (stage 5).
    sign_in: Literal["local"]
    demo_show_risk: bool = False
    # Turned off only for http://localhost, where Safari refuses Secure cookies.
    cookie_secure: bool = True
    # "off" shows the rule-based result alone. See AgentSettings.
    agents: Literal["off", "stand-in", "bedrock"] = "off"

    @field_validator("allowed_origins", mode="before")
    @classmethod
    def split(cls, value: str | list[str]) -> list[str]:
        return value.split(",") if isinstance(value, str) else value


class AgentSettings(BaseSettings):
    # "stand-in" is a script without AI, to see and test the pages without an AWS account.
    agents: Literal["off", "stand-in", "bedrock"] = "off"
    agent_model: str = "us.anthropic.claude-opus-5-6"
    agent_effort: Literal["low", "medium", "high"] = "medium"
    aws_region: str = "us-east-1"


class WorkerSettings(AgentSettings):
    database_url: str
    cache_url: str


@lru_cache
def get_settings() -> Settings:
    return Settings()
