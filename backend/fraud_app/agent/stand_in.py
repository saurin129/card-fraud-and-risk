"""A stand-in for Claude that follows a fixed script. No AI, no network and no cost.

It lets the whole path be seen and tested without an AWS account: lookups, limits, saving and the
pages. Its answers say what it is and never change a score.
"""

import json
from itertools import count
from types import SimpleNamespace
from typing import Any

NAME = "stand-in"
_LOOKUPS = {"F3": "get_location_history", "F4": "get_location_history", "F11": "get_tip_history"}
_ids = count(1)


def _reply(stop_reason: str, *content: SimpleNamespace) -> SimpleNamespace:
    usage = SimpleNamespace(
        input_tokens=0,
        output_tokens=0,
        cache_creation_input_tokens=0,
        cache_read_input_tokens=0,
    )
    return SimpleNamespace(stop_reason=stop_reason, content=list(content), usage=usage)


def _text(value: dict[str, Any]) -> SimpleNamespace:
    return _reply("end_turn", SimpleNamespace(type="text", text=json.dumps(value)))


class StandIn:
    def __init__(self) -> None:
        self.messages = self

    def create(self, *, messages: list[dict[str, Any]], **request: Any) -> SimpleNamespace:
        given = json.loads(messages[0]["content"])
        if "tools" not in request:
            advice = {
                "low": "The rest looks like your normal spending.",
                "review": "Please make sure you recognize this charge.",
                "high": "If you did not make this charge, contact your bank.",
            }
            return _text({"text": f"{given['what_stood_out'][0]} {advice[given['level']]}"})
        if len(messages) == 1:
            codes = [s["code"] for s in given["signals"]]
            names = ["get_recent_transactions", *(_LOOKUPS[c] for c in codes if c in _LOOKUPS)]
            calls = [
                SimpleNamespace(type="tool_use", id=f"stand_in_{next(_ids)}", name=n, input={})
                for n in dict.fromkeys(names)
            ]
            return _reply("tool_use", *calls)
        looked = len(messages[-1]["content"])
        return _text(
            {
                "adjustment": 0,
                "reason_codes": [],
                "summary": f"This is a scripted stand-in, not AI. Lookups made: {looked}. It "
                "always leaves the score as it is. Connect Amazon Bedrock for a real review.",
            }
        )
