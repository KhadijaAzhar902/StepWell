"""What the API accepts and returns."""

import uuid
from datetime import datetime
from typing import Annotated, Any, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, JsonValue

from ..engine.models import Run, RunStatus, Step, StepKind, StepStatus
from ..engine.rules import Resolution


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


class StepOut(Out):
    id: uuid.UUID
    run_id: uuid.UUID
    seq: int
    kind: StepKind
    status: StepStatus
    name: str
    input: dict[str, Any] | None
    output: dict[str, Any] | None
    error: str | None
    attempt: int
    input_tokens: int
    output_tokens: int
    decided_by: str | None
    decision_note: str | None
    created_at: datetime
    started_at: datetime | None
    settled_at: datetime | None


class RunDetail(RunOut):
    steps: list[StepOut]

    @classmethod
    def of(cls, run: Run, steps: list[Step]) -> Self:
        fields = RunOut.model_validate(run).model_dump()
        return cls(**fields, steps=[StepOut.model_validate(s) for s in steps])


class InboxItem(BaseModel):
    step: StepOut
    run: RunOut


class DecisionIn(In):
    approve: bool
    note: Note | None = None


class ResolutionIn(In):
    resolution: Resolution
    content: Text | None = None
    note: Note | None = None
