"""The request sent to Claude, and what each kind of answer means."""

import json
from collections.abc import Callable
from typing import Any

import anthropic
import httpx2
import pytest

from stepwell_sdk import Claude, ModelCall, ModelError

CALL = ModelCall(
    model="claude-opus-5-6",
    instructions="Be brief.",
    tools=[{"name": "t", "description": "d", "input_schema": {"type": "object"}}],
    messages=[{"role": "user", "content": "Hi"}],
)
CONTENT = [
    {"type": "thinking", "thinking": "", "signature": "abc"},
    {"type": "tool_use", "id": "t1", "name": "t", "input": {"a": 1}},
]


def claude(answer: Callable[[httpx2.Request], httpx2.Response], **options: Any) -> Claude:
    http = anthropic.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(answer))
    client = anthropic.AsyncAnthropic(api_key="test", http_client=http, max_retries=0)
    return Claude(client, **options)


async def test_a_reply_is_passed_on_unchanged() -> None:
    sent: list[httpx2.Request] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        usage = {"input_tokens": 3, "cache_read_input_tokens": 100, "output_tokens": 7}
        body = {"id": "m", "type": "message", "role": "assistant", "model": "claude-opus-5-6"}
        return httpx2.Response(
            200, json={**body, "content": CONTENT, "stop_reason": "tool_use", "usage": usage}
        )

    reply = await claude(answer)(CALL)
    assert reply.content == CONTENT, "altered thinking blocks would be rejected later"
    assert (reply.stop_reason, reply.input_tokens, reply.output_tokens) == ("tool_use", 103, 7)
    body = json.loads(sent[0].content)
    assert (body["system"], body["messages"]) == ("Be brief.", CALL.messages)
    assert (body["tools"], body["fallbacks"]) == (CALL.tools, "default")
    assert "server-side-fallback-2026-07-01" in sent[0].headers["anthropic-beta"]

    await claude(answer, fallbacks=False)(CALL)
    assert "fallbacks" not in json.loads(sent[1].content)


@pytest.mark.parametrize(
    ("status", "expected"),
    [(400, ModelError), (401, ModelError), (429, anthropic.APIStatusError)]
    + [(s, anthropic.APIStatusError) for s in (500, 529)],
)
async def test_only_hopeless_errors_are_final(status: int, expected: type[Exception]) -> None:
    def answer(_: httpx2.Request) -> httpx2.Response:
        error = {"type": "x", "message": "no"}
        return httpx2.Response(status, json={"type": "error", "error": error})

    with pytest.raises(expected):
        await claude(answer)(CALL)
