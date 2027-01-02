"""What differs between the Claude models on Bedrock. Set AGENT_MODEL to use another one.

Prices are Bedrock's for the "us." models on 2026-12-31, in US dollars per million tokens: the
list price plus 10 percent for staying in the US.
"""

from dataclasses import dataclass
from typing import Any

OLDER_API = "bedrock-2023-05-31"


@dataclass(frozen=True)
class ModelFacts:
    input_usd: float
    output_usd: float
    takes_effort: bool = True
    older_api: bool = False  # models before 4.7 refuse the version our library sends


KNOWN = {
    "us.anthropic.claude-opus-5-6": ModelFacts(4.40, 22),
    "us.anthropic.claude-sonnet-5-6": ModelFacts(2.20, 11),
    "us.anthropic.claude-haiku-5-5": ModelFacts(0.11, 0.55),
    "us.anthropic.claude-sonnet-4-6": ModelFacts(3.30, 16.50, older_api=True),
    "us.anthropic.claude-haiku-4-5-20251001-v1:0": ModelFacts(
        1.10, 5.50, takes_effort=False, older_api=True
    ),
}


def options(model: str, effort: str, output: dict[str, Any]) -> dict[str, Any]:
    """The part of a request that depends on the model. A model not listed is sent as a new one."""
    facts = KNOWN.get(model)
    request: dict[str, Any] = {"output_config": dict(output)}
    if facts is None or facts.takes_effort:
        request["output_config"]["effort"] = effort
    if facts is not None and facts.older_api:
        request["extra_body"] = {"anthropic_version": OLDER_API}
    return request


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> float | None:
    """A little high, because cached input is cheaper. None when the price is not listed here."""
    facts = KNOWN.get(model)
    if facts is None:
        return None
    return (input_tokens * facts.input_usd + output_tokens * facts.output_usd) / 1e6
