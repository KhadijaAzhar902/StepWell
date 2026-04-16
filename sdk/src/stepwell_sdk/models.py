"""Calling the model."""

from dataclasses import dataclass
from typing import Any, Protocol


class ModelError(Exception):
    """The request can never succeed, so trying again is pointless."""


@dataclass(frozen=True)
class ModelCall:
    model: str
    instructions: str
    tools: list[dict[str, Any]]
    messages: list[dict[str, Any]]


@dataclass(frozen=True)
class ModelReply:
    stop_reason: str
    content: list[dict[str, Any]]
    input_tokens: int = 0
    output_tokens: int = 0


class Model(Protocol):
    async def __call__(self, call: ModelCall) -> ModelReply: ...
