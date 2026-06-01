"""Bridge Fategym worlds into tau2 ToolKit classes."""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Callable

from fategym.db_adapters import merge_initialization_state
from fategym.world.runtime import ToolExecutionError, world_for_domain


class FategymWorldToolkitMixin:
    """Override tool execution to route through a Fategym world backend."""

    _world_domain: str
    _compile_fn: Callable[[dict[str, Any]], dict[str, Any]]
    _empty_db_payload: dict[str, Any]
    _world: Any

    def _init_fategym_world(
        self,
        *,
        domain: str,
        compile_fn: Callable[[dict[str, Any]], dict[str, Any]],
        db_cls: type,
        empty_db_payload: dict[str, Any],
    ) -> None:
        self._world_domain = domain
        self._compile_fn = compile_fn
        self._empty_db_payload = empty_db_payload
        self._world = world_for_domain(domain, {})
        super().__init__(db_cls.model_validate(empty_db_payload))

    def update_db(self, update_data: dict[str, Any] | None = None) -> None:
        if not update_data:
            return
        merged = merge_initialization_state(update_data)
        self._world = world_for_domain(self._world_domain, merged)
        payload = self._compile_fn(self._world.state)
        self.db = type(self.db).model_validate(payload)

    def use_tool(self, tool_name: str, **kwargs: Any) -> Any:
        try:
            result = self._world.call(tool_name, kwargs)
        except ToolExecutionError as exc:
            raise ValueError(str(exc)) from exc
        payload = self._compile_fn(self._world.state)
        self.db = type(self.db).model_validate(payload)
        return result
