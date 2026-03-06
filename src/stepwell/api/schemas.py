"""What the API accepts and returns."""

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, JsonValue

from ..engine.models import RunStatus


def _without_nul(value: str) -> str:
    # PostgreSQL text cannot hold NUL characters.
    if "\x00" in value:
        raise ValueError("must not contain NUL characters")
    return value


type Text = Annotated[str, Field(max_length=100_000), AfterValidator(_without_nul)]
type Note = Annotated[str, Field(max_length=2_000), AfterValidator(_without_nul)]
type Name = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")]


class In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ToolIn(In):
    name: Name
    description: Text
    input_schema: dict[str, JsonValue]
    needs_approval: bool = False
    retry_safe: bool = False


class AgentIn(In):
    model: Annotated[str, Field(min_length=1, max_length=100)]
    instructions: Text = ""
    tools: Annotated[list[ToolIn], Field(max_length=100)] = []
    max_turns: Annotated[int, Field(ge=1, le=200)] = 30


class AgentOut(Out):
    id: uuid.UUID
    name: str
    model: str
    max_turns: int
    created_at: datetime


class RunIn(In):
    agent_id: uuid.UUID
    input: Annotated[Text, Field(min_length=1)]
    request_key: Annotated[Note, Field(min_length=1, max_length=200)] | None = None


class RunOut(Out):
    id: uuid.UUID
    agent_id: uuid.UUID
    status: RunStatus
    input: str
    output: str | None
    error: str | None
    created_at: datetime
    finished_at: datetime | None
