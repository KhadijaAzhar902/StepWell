"""Turning functions into tools and calling them."""

import asyncio
import time
from typing import Annotated, Any, Literal

import pytest
from pydantic import BaseModel, Field

from stepwell_sdk import Agent, Context, ToolError

CONTEXT = Context(run_id="r", idempotency_key="k", attempt=1)


class Item(BaseModel):
    sku: str
    count: int = 1


@pytest.fixture
def agent() -> Agent:
    return Agent("a", model="m")


async def call(agent: Agent, name: str, **input: Any) -> str:
    return await agent.tools[name].call(CONTEXT, input)


def test_the_schema_comes_from_the_signature(agent: Agent) -> None:
    @agent.tool(needs_approval=True)
    def refund(
        context: Context,
        order: str,
        cents: Annotated[int, Field(gt=0, description="Amount")],
        reason: Literal["late", "broken"] = "late",
    ) -> None:
        """Refund an order."""

    [tool] = agent.definition()["tools"]
    assert tool == {
        "name": "refund",
        "description": "Refund an order.",
        "needs_approval": True,
        "retry_safe": False,
        "input_schema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["order", "cents"],
            "properties": {
                "order": {"type": "string"},
                "cents": {"type": "integer", "exclusiveMinimum": 0, "description": "Amount"},
                "reason": {"type": "string", "enum": ["late", "broken"], "default": "late"},
            },
        },
    }


async def test_arguments_arrive_with_their_types(agent: Agent) -> None:
    seen: list[object] = []

    @agent.tool()
    def add(context: Context, schema: Item, copy: list[int]) -> dict[str, int]:
        seen.extend([context, schema, copy])
        return {"added": 1}

    assert await call(agent, "add", schema={"sku": "x"}, copy=[1]) == '{"added":1}'
    assert seen == [CONTEXT, Item(sku="x"), [1]]


async def test_invalid_input_never_reaches_the_tool(agent: Agent) -> None:
    @agent.tool()
    def pay(cents: int) -> None:
        raise AssertionError("must not run")

    for bad in ({}, {"cents": "lots"}, {"cents": 1, "extra": 2}):
        with pytest.raises(ToolError, match="Invalid input"):
            await call(agent, "pay", **bad)


async def test_a_slow_tool_times_out_without_blocking_others(agent: Agent) -> None:
    @agent.tool(timeout=0.05)
    def slow() -> None:
        time.sleep(0.3)

    @agent.tool(timeout=0.05)
    async def slow_async() -> None:
        await asyncio.sleep(10)

    for name in ("slow", "slow_async"):
        with pytest.raises(TimeoutError):
            await call(agent, name)


def test_mistakes_are_caught_when_the_tool_is_defined(agent: Agent) -> None:
    def untyped(x) -> None: ...  # type: ignore[no-untyped-def]

    def many(*xs: int) -> None: ...

    for bad in (untyped, many):
        with pytest.raises(TypeError):
            agent.tool()(bad)

    def one() -> None: ...

    agent.tool()(one)
    with pytest.raises(ValueError, match="already has"):
        agent.tool()(one)


async def test_long_results_are_cut(agent: Agent) -> None:
    @agent.tool()
    def big() -> str:
        return "x" * 200_000

    assert len(await call(agent, "big")) < 100_100
