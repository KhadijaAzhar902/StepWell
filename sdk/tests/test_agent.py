"""Turning functions into tools and calling them."""

from typing import Annotated, Literal

import pytest
from pydantic import BaseModel, Field
from stepwell_sdk import Agent, Context

CONTEXT = Context(run_id="r", idempotency_key="k", attempt=1)


class Item(BaseModel):
    sku: str
    count: int = 1


@pytest.fixture
def agent() -> Agent:
    return Agent("a", model="m")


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
