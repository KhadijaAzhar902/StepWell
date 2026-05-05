"""Calling the model.

The anthropic package is slow to import, so it is loaded only when Claude is used.
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    import anthropic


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


class Claude:
    """Calls Claude with your own credentials.

    If a safety classifier declines a request, the API tries it again on a
    fallback model. Pass fallbacks=False to turn that off.
    """

    def __init__(
        self,
        client: "anthropic.AsyncAnthropic | None" = None,
        *,
        max_tokens: int = 16_000,
        fallbacks: bool = True,
    ) -> None:
        import anthropic

        self._client = client or anthropic.AsyncAnthropic()
        self._max_tokens = max_tokens
        self._extra: dict[str, Any] = {}
        if fallbacks:
            self._extra = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}

    async def __call__(self, call: ModelCall) -> ModelReply:
        import anthropic

        request: dict[str, Any] = {
            "model": call.model,
            "max_tokens": self._max_tokens,
            "messages": call.messages,
            "cache_control": {"type": "ephemeral"},
            **self._extra,
        }
        if call.instructions:
            request["system"] = call.instructions
        if call.tools:
            request["tools"] = call.tools
        try:
            reply = await self._client.beta.messages.create(**request)
        except anthropic.APIStatusError as error:
            if error.status_code in (408, 409, 429) or error.status_code >= 500:
                raise
            raise ModelError(str(error)) from error
        usage = reply.usage
        cached = (usage.cache_creation_input_tokens or 0) + (usage.cache_read_input_tokens or 0)
        return ModelReply(
            stop_reason=reply.stop_reason or "",
            content=[block.to_dict() for block in reply.content],
            input_tokens=usage.input_tokens + cached,
            output_tokens=usage.output_tokens,
        )
