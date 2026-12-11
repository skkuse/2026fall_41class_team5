from __future__ import annotations

import inspect
import time
from collections.abc import Callable
from typing import Any


class ToolLimitError(RuntimeError):
    pass


class BudgetExceeded(RuntimeError):
    pass


class ToolRegistry:
    def __init__(
        self,
        per_tool_limit: int = 3,
        turn_budget_seconds: float = 30.0,
        fallback: Callable | None = None,
        allowed_tools: set[str] | frozenset[str] | None = None,
        on_call: Callable[[str, tuple[str, ...]], None] | None = None,
        on_reject: Callable[[str], None] | None = None,
        on_done: Callable[[str, int], None] | None = None,
    ):
        self.per_tool_limit = per_tool_limit
        self.turn_budget_seconds = turn_budget_seconds
        self.fallback = fallback
        self.allowed_tools = set(allowed_tools) if allowed_tools is not None else None
        self.on_call = on_call
        self.on_reject = on_reject  # NFR-SEC-07: every rejected tool is recorded
        self.on_done = on_done  # FR-AGT-10: per-call duration in ms
        self._tools: dict[str, Callable] = {}
        self._counts: dict[str, int] = {}
        self._started = time.monotonic()

    def register(self, name: str, function: Callable) -> None:
        if self.allowed_tools is not None and name not in self.allowed_tools:
            self._reject(name)
            raise KeyError(f"tool is not whitelisted: {name}")
        self._tools[name] = function

    def call(self, name: str, *args: Any, **kwargs: Any) -> Any:
        if time.monotonic() - self._started >= self.turn_budget_seconds:
            raise BudgetExceeded("agent turn budget exceeded")
        count = self._counts.get(name, 0)
        if count >= self.per_tool_limit:
            raise ToolLimitError(f"tool call limit exceeded: {name}")
        function = self._tools.get(name)
        if function is None:
            if self.fallback is None or (self.allowed_tools is not None and name not in self.allowed_tools):
                self._reject(name)
                raise KeyError(name)
            return self.fallback(name, args, kwargs)
        self._counts[name] = count + 1
        if self.on_call is not None:
            self.on_call(name, tuple(kwargs.keys()))
        started = time.monotonic()
        try:
            return function(*args, **kwargs)
        finally:
            if self.on_done is not None:
                self.on_done(name, round((time.monotonic() - started) * 1000))

    def _reject(self, name: str) -> None:
        if self.on_reject is not None:
            self.on_reject(name)

    async def acall(self, name: str, *args: Any, **kwargs: Any) -> Any:
        result = self.call(name, *args, **kwargs)
        return await result if inspect.isawaitable(result) else result
