"""A scripted stand-in for an LLM, implementing the Agents SDK Model interface.

Each call to get_response consumes the next scripted turn. A turn is either a tool call,
a final JSON output, or a callable that builds one of those from the conversation so far
(so a fake specialist can cite evidence IDs that the real tools returned).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from agents.items import ModelResponse
from agents.models.interface import Model
from agents.usage import Usage
from openai.types.responses import ResponseFunctionToolCall, ResponseOutputMessage, ResponseOutputText


class ToolCall:
    def __init__(self, name: str, arguments: dict[str, Any]) -> None:
        self.name, self.arguments = name, arguments


class Final:
    def __init__(self, payload: dict[str, Any]) -> None:
        self.payload = payload


class Fail:
    def __init__(self, error: Exception) -> None:
        self.error = error


Turn = ToolCall | Final | Fail | Callable[[list[Any]], "ToolCall | Final"]


class ScriptedModel(Model):
    def __init__(self, name: str, turns: list[Turn]) -> None:
        self.model = f"fake/{name}"
        self.turns = list(turns)
        self.calls = 0

    async def get_response(self, system_instructions, input, model_settings, tools, output_schema, handoffs, tracing, **kwargs):
        if not self.turns:
            raise AssertionError(f"{self.model} was called more times than scripted")
        turn = self.turns.pop(0)
        self.calls += 1
        if callable(turn) and not isinstance(turn, (ToolCall, Final, Fail)):
            turn = turn(input if isinstance(input, list) else [input])
        if isinstance(turn, Fail):
            raise turn.error
        usage = Usage(requests=1, input_tokens=100, output_tokens=20, total_tokens=120)
        if isinstance(turn, ToolCall):
            item = ResponseFunctionToolCall(
                id=f"fc_{self.calls}", call_id=f"call_{self.model}_{self.calls}", type="function_call",
                name=turn.name, arguments=json.dumps(turn.arguments),
            )
        else:
            item = ResponseOutputMessage(
                id=f"msg_{self.calls}", type="message", role="assistant", status="completed",
                content=[ResponseOutputText(type="output_text", text=json.dumps(turn.payload), annotations=[])],
            )
        return ModelResponse(output=[item], usage=usage, response_id=None)

    def stream_response(self, *args, **kwargs):  # pragma: no cover - not used
        raise NotImplementedError


def last_tool_output(items: list[Any]) -> dict[str, Any]:
    for item in reversed(items):
        if isinstance(item, dict) and item.get("type") == "function_call_output":
            return json.loads(item["output"])
    raise AssertionError("no tool output in the conversation")
