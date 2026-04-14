"""Agents and their tools."""

import asyncio
import inspect
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, TypeVar, get_type_hints

from pydantic import BaseModel, ConfigDict, Field, ValidationError, create_model
from pydantic_core import to_json

F = TypeVar("F", bound=Callable[..., Any])

_MAX_RESULT = 100_000


class ToolError(Exception):
    """The action definitely did not take effect. The model is told why.

    Raise anything else, and Stepwell treats the result as uncertain.
    """


@dataclass(frozen=True)
class Context:
    """Passed to a tool that has a parameter of this type."""

    run_id: str
    idempotency_key: str
    attempt: int


class Tool:
    def __init__(
        self,
        function: Callable[..., Any],
        *,
        needs_approval: bool,
        retry_safe: bool,
        timeout: float,
    ) -> None:
        self.name = function.__name__
        self.description = inspect.getdoc(function) or ""
        self.needs_approval, self.retry_safe = needs_approval, retry_safe
        self._function, self._timeout = function, timeout
        self._context: str | None = None
        self._fields: dict[str, str] = {}

        hints = get_type_hints(function, include_extras=True)
        fields: dict[str, Any] = {}
        for name, parameter in inspect.signature(function).parameters.items():
            if parameter.kind not in (parameter.POSITIONAL_OR_KEYWORD, parameter.KEYWORD_ONLY):
                raise TypeError(f"{self.name}: *args and **kwargs are not supported")
            if name not in hints:
                raise TypeError(f"{self.name}: parameter {name} needs a type")
            if hints[name] is Context:
                self._context = name
                continue
            default = ... if parameter.default is parameter.empty else parameter.default
            # Neutral field names, so that a parameter may be called "schema" or "copy".
            self._fields[f"p{len(fields)}"] = name
            fields[f"p{len(fields)}"] = (hints[name], Field(default, alias=name, title=""))
        self._input: type[BaseModel] = create_model(
            self.name, __config__=ConfigDict(extra="forbid"), **fields
        )

    def definition(self) -> dict[str, Any]:
        schema = self._input.model_json_schema()
        schema.pop("title", None)
        for field in schema.get("properties", {}).values():
            field.pop("title", None)
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": schema,
            "needs_approval": self.needs_approval,
            "retry_safe": self.retry_safe,
        }

    async def call(self, context: Context, input: dict[str, Any]) -> str:
        try:
            values = self._input.model_validate(input)
        except ValidationError as error:
            details = error.errors(include_url=False, include_context=False, include_input=False)
            problems = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in details)
            raise ToolError(f"Invalid input: {problems}") from error
        arguments = {name: getattr(values, field) for field, name in self._fields.items()}
        if self._context:
            arguments[self._context] = context
        async with asyncio.timeout(self._timeout):
            if inspect.iscoroutinefunction(self._function):
                result = await self._function(**arguments)
            else:
                result = await asyncio.to_thread(self._function, **arguments)
        return _as_text(result)


class Agent:
    """A model, its instructions and the tools it may use."""

    def __init__(
        self, name: str, *, model: str, instructions: str = "", max_turns: int = 30
    ) -> None:
        self.name, self.model = name, model
        self.instructions, self.max_turns = instructions, max_turns
        self.tools: dict[str, Tool] = {}

    def tool(
        self, *, needs_approval: bool = False, retry_safe: bool = False, timeout: float = 300
    ) -> Callable[[F], F]:
        """Offer a function to the model. Its docstring and types describe it.

        needs_approval: a person must agree before each call.
        retry_safe: running it twice does no harm, so a crash may repeat it.
        timeout: seconds before the result counts as uncertain.
        """

        def add(function: F) -> F:
            tool = Tool(
                function, needs_approval=needs_approval, retry_safe=retry_safe, timeout=timeout
            )
            if tool.name in self.tools:
                raise ValueError(f"{self.name} already has a tool named {tool.name}")
            self.tools[tool.name] = tool
            return function

        return add

    def definition(self) -> dict[str, Any]:
        return {
            "model": self.model,
            "instructions": self.instructions,
            "max_turns": self.max_turns,
            "tools": [t.definition() for t in self.tools.values()],
        }


def _as_text(result: object) -> str:
    if result is None:
        return "Done."
    text = result if isinstance(result, str) else to_json(result, fallback=str).decode()
    if len(text) > _MAX_RESULT:
        text = text[:_MAX_RESULT] + "\n[The rest was cut off.]"
    return text
