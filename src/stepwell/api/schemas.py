"""What the API accepts and returns."""

import uuid
from datetime import date, datetime, timedelta
from typing import Annotated, Any, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, JsonValue

from ..accounts.models import Role
from ..engine.models import KeyScope, Run, RunStatus, Step, StepKind, StepStatus
from ..engine.rules import Outcome, Resolution
from ..engine.service import Work


def _has_nul(value: JsonValue) -> bool:
    match value:
        case str():
            return "\x00" in value
        case list():
            return any(map(_has_nul, value))
        case dict():
            return any("\x00" in k or _has_nul(v) for k, v in value.items())
    return False


def _without_nul[T: JsonValue](value: T) -> T:
    # PostgreSQL text cannot hold NUL characters.
    if _has_nul(value):
        raise ValueError("must not contain NUL characters")
    return value


type Text = Annotated[str, Field(max_length=100_000), AfterValidator(_without_nul)]
type Note = Annotated[str, Field(max_length=2_000), AfterValidator(_without_nul)]
type Json = Annotated[dict[str, JsonValue], AfterValidator(_without_nul)]
type Name = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")]


class In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ToolIn(In):
    name: Name
    description: Text
    input_schema: Json
    needs_approval: bool = False
    retry_safe: bool = False


class AgentIn(In):
    model: Annotated[Note, Field(min_length=1, max_length=100)]
    instructions: Text = ""
    tools: Annotated[list[ToolIn], Field(max_length=100)] = []
    max_turns: Annotated[int, Field(ge=1, le=200)] = 30


class AgentOut(Out):
    id: uuid.UUID
    name: str
    model: str
    instructions: str
    tools: list[dict[str, Any]]
    max_turns: int
    registered_at: datetime
    last_seen_at: datetime | None


class RegisteredOut(AgentOut):
    # The versions this worker should ask for work on.
    serves: list[uuid.UUID]


class RunIn(In):
    agent: Name
    input: Annotated[Text, Field(min_length=1)]
    request_key: Annotated[Note, Field(min_length=1, max_length=200)] | None = None


class RunOut(Out):
    id: uuid.UUID
    agent_id: uuid.UUID
    agent_name: str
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


class ClaimIn(In):
    lease_id: uuid.UUID
    agent_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=100)]


class ReportIn(In):
    lease_id: uuid.UUID
    outcome: Outcome
    output: Json | None = None
    error: Text | None = None
    input_tokens: Annotated[int, Field(ge=0)] = 0
    output_tokens: Annotated[int, Field(ge=0)] = 0
    more: bool = True


class LeaseIn(In):
    lease_id: uuid.UUID


class LeaseOut(BaseModel):
    held: bool


class ToolOut(Out):
    name: str
    description: str
    input_schema: dict[str, Any]


class ModelCall(BaseModel):
    """Everything to send to the model, from the version the run began with."""

    model: str
    instructions: str
    tools: list[ToolOut]
    messages: list[dict[str, Any]]


class WorkOut(BaseModel):
    run_id: uuid.UUID
    step_id: uuid.UUID
    agent_name: str
    kind: StepKind
    name: str
    attempt: int
    input: dict[str, Any] | None  # for tools
    model_call: ModelCall | None  # for model calls
    lease_seconds: float

    @classmethod
    def of(cls, work: Work | None, lease: timedelta) -> Self | None:
        if work is None:
            return None
        agent, step, call = work.agent, work.step, None
        if work.messages is not None:
            call = ModelCall(
                model=agent.model,
                instructions=agent.instructions,
                tools=[ToolOut.model_validate(t, from_attributes=False) for t in agent.tools],
                messages=work.messages,
            )
        return cls(
            run_id=work.run.id,
            step_id=step.id,
            agent_name=agent.name,
            kind=StepKind(step.kind),
            name=step.name,
            attempt=step.attempt,
            input=step.input,
            model_call=call,
            lease_seconds=lease.total_seconds(),
        )


type Label = Annotated[Note, Field(min_length=1, max_length=100)]
type Email = Annotated[Note, Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)]
# Only Slack's own address, so that nobody can make the server call internal services.
type SlackWebhook = Annotated[
    str, Field(pattern=r"^https://hooks\.slack\.com/services/[A-Za-z0-9/]+$", max_length=300)
]
type NewPassword = Annotated[str, Field(min_length=12, max_length=200)]
type AnyPassword = Annotated[str, Field(max_length=200)]


class SignUpIn(In):
    email: Email
    name: Label
    password: NewPassword
    team: Label | None = None
    invitation: Label | None = None


class SignInIn(In):
    email: Email
    password: AnyPassword


class PasswordIn(In):
    old: AnyPassword
    new: NewPassword


class TeamIn(In):
    name: Label


class TeamOut(BaseModel):
    id: uuid.UUID
    name: str
    role: Role


class MeOut(BaseModel):
    email: str
    name: str
    teams: list[TeamOut]


class RoleIn(In):
    role: Role


class MemberOut(BaseModel):
    id: uuid.UUID
    name: str
    email: str
    role: Role


class InvitationIn(In):
    email: Email
    role: Role


class InvitationOut(Out):
    id: uuid.UUID
    email: str
    role: Role
    expires_at: datetime


class NewInvitationOut(InvitationOut):
    token: str


class TokenIn(In):
    token: Label


class InvitedToOut(BaseModel):
    team: str
    email: str
    role: Role


class KeyIn(In):
    name: Label
    scope: KeyScope


class KeyOut(Out):
    id: uuid.UUID
    name: str
    scope: KeyScope
    created_at: datetime


class NewKeyOut(KeyOut):
    secret: str


class AuditOut(Out):
    id: uuid.UUID
    actor: str
    action: str
    target: str
    details: dict[str, Any]
    created_at: datetime


class UsageOut(Out):
    day: date
    agent_name: str
    runs: int
    model_calls: int
    tool_calls: int
    input_tokens: int
    output_tokens: int


class MonthOut(Out):
    tokens: int
    limit: int | None
    paused: bool
    days: list[UsageOut]


class SettingsIn(In):
    """Only the settings that are sent are changed."""

    name: Label = ""
    monthly_token_limit: Annotated[int, Field(ge=0, le=10**15)] | None = None
    retention_days: Annotated[int, Field(ge=1, le=3650)] | None = None
    slack_webhook: SlackWebhook | None = None


class SettingsOut(Out):
    name: str
    monthly_token_limit: int | None
    retention_days: int | None
    slack_connected: bool
