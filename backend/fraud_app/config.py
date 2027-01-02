from functools import lru_cache
from typing import Annotated, Literal, Self

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode


class Settings(BaseSettings):
    """Read from environment variables. A missing required value stops the app."""

    database_url: str
    cache_url: str
    # Addresses the web page is served from. Requests that change data must come from one.
    allowed_origins: Annotated[list[str], NoDecode]
    # "local" keeps accounts in our own database, for development only. AWS uses Cognito.
    sign_in: Literal["local", "cognito"]
    cognito_pool_id: str = ""
    cognito_client_id: str = ""
    cognito_client_secret: SecretStr = SecretStr("")
    aws_region: str = "us-east-1"
    # CloudFront adds this to every request. With it set, requests that go around CloudFront are
    # refused, and the visitor's address is the one CloudFront reports.
    origin_secret: SecretStr | None = None
    demo_show_risk: bool = False
    # Turned off only for http://localhost, where Safari refuses Secure cookies.
    cookie_secure: bool = True
    # "off" shows the rule-based result alone. See AgentSettings.
    agents: Literal["off", "stand-in", "bedrock"] = "off"

    @field_validator("allowed_origins", mode="before")
    @classmethod
    def split(cls, value: str | list[str]) -> list[str]:
        return value.split(",") if isinstance(value, str) else value

    @model_validator(mode="after")
    def complete(self) -> Self:
        if self.sign_in == "cognito" and not (
            self.cognito_pool_id
            and self.cognito_client_id
            and self.cognito_client_secret.get_secret_value()
            and self.origin_secret
            and self.origin_secret.get_secret_value()
        ):
            raise ValueError("Cognito sign-in also needs its pool, client and the origin secret")
        return self


class AgentSettings(BaseSettings):
    # "stand-in" is a script without AI, to see and test the pages without an AWS account.
    agents: Literal["off", "stand-in", "bedrock"] = "off"
    agent_model: str = "us.anthropic.claude-sonnet-4-6"
    agent_effort: Literal["low", "medium", "high"] = "medium"
    aws_region: str = "us-east-1"


class WorkerSettings(AgentSettings):
    database_url: str
    cache_url: str
    # On AWS, the CloudWatch namespace for the queue length. Empty sends nothing.
    metrics_namespace: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
