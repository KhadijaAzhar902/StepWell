"""Database tables."""

import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    LargeBinary,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    type_annotation_map = {  # noqa: RUF012
        datetime: DateTime(timezone=True),
        # Not JSONB, which reorders keys: the model's own words must be replayed unchanged.
        dict[str, Any]: JSON,
        list[Any]: JSON,
    }


class RunStatus(enum.StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    WAITING = "waiting"  # a person must approve or review something
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


FINAL = frozenset({RunStatus.COMPLETED, RunStatus.FAILED, RunStatus.CANCELLED})


class StepKind(enum.StrEnum):
    MODEL = "model"
    TOOL = "tool"


class StepStatus(enum.StrEnum):
    AWAITING_APPROVAL = "awaiting_approval"
    READY = "ready"
    STARTED = "started"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    REJECTED = "rejected"
    UNKNOWN = "unknown"  # it may or may not have happened


SETTLED = frozenset({StepStatus.SUCCEEDED, StepStatus.FAILED, StepStatus.REJECTED})


def one_of(column: str, values: type[enum.StrEnum]) -> CheckConstraint:
    allowed = ", ".join(f"'{v.value}'" for v in values)
    return CheckConstraint(f"{column} IN ({allowed})", name=f"{column}_valid")


class KeyScope(enum.StrEnum):
    WORKER = "worker"  # carry out steps; can never approve them
    MANAGE = "manage"  # start, inspect, approve and cancel runs


class Team(Base):
    __tablename__ = "teams"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid7)
    name: Mapped[str]
    monthly_token_limit: Mapped[int | None] = mapped_column(BigInteger)
    retention_days: Mapped[int | None]  # empty keeps finished runs for ever
    slack_webhook: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class ApiKey(Base):
    __tablename__ = "api_keys"
    __table_args__ = (one_of("scope", KeyScope),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid7)
    team_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("teams.id", ondelete="CASCADE"))
    name: Mapped[str]
    scope: Mapped[str]
    key_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    revoked_at: Mapped[datetime | None]


class Agent(Base):
    """One immutable version of an agent. A run keeps the version it began with."""

    __tablename__ = "agents"
    __table_args__ = (UniqueConstraint("team_id", "name", "digest"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid7)
    team_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("teams.id", ondelete="CASCADE"))
    name: Mapped[str]
    digest: Mapped[str]
    model: Mapped[str]
    instructions: Mapped[str]
    tools: Mapped[list[Any]]
    max_turns: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    # New runs use the version registered last, so rolling back a deployment works.
    registered_at: Mapped[datetime] = mapped_column(server_default=func.now())
    last_seen_at: Mapped[datetime | None]  # when a worker last asked for work


class Run(Base):
    __tablename__ = "runs"
    __table_args__ = (
        one_of("status", RunStatus),
        UniqueConstraint("team_id", "request_key"),
        Index(
            "runs_claimable",
            "team_id",
            "available_at",
            postgresql_where=text("status IN ('queued', 'running')"),
        ),
        Index("runs_recent", "team_id", "id"),
        Index("runs_lease", "lease_id", unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid7)
    team_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("teams.id", ondelete="CASCADE"))
    agent_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agents.id"))
    agent_name: Mapped[str]
    request_key: Mapped[str | None]
    input: Mapped[str]
    status: Mapped[str] = mapped_column(default=RunStatus.QUEUED)
    output: Mapped[str | None]
    error: Mapped[str | None]
    # While queued: the earliest start. While running: when the lease expires.
    available_at: Mapped[datetime]
    lease_id: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime]
    finished_at: Mapped[datetime | None]


class Step(Base):
    """One model call or tool call. Settled steps are never changed."""

    __tablename__ = "steps"
    __table_args__ = (
        one_of("kind", StepKind),
        one_of("status", StepStatus),
        UniqueConstraint("run_id", "seq"),
        UniqueConstraint("run_id", "tool_use_id"),
    )

    # Doubles as the idempotency key given to the tool.
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid7)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"))
    seq: Mapped[int]
    kind: Mapped[str]
    status: Mapped[str]
    name: Mapped[str]
    tool_use_id: Mapped[str | None]
    input: Mapped[dict[str, Any] | None]
    output: Mapped[dict[str, Any] | None]
    error: Mapped[str | None]
    attempt: Mapped[int] = mapped_column(default=0)
    lease_id: Mapped[uuid.UUID | None]  # the lease that last started it
    input_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    output_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    decided_by: Mapped[str | None]
    decision_note: Mapped[str | None]
    created_at: Mapped[datetime]
    started_at: Mapped[datetime | None]
    settled_at: Mapped[datetime | None]
