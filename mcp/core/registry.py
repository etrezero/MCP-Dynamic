import asyncio
import inspect
from typing import Any, Callable, Dict, Optional


class ToolRegistry:
    """Simple in-process registry for MCP tools.

    Usage:
        register_tool("name", func)
        tool = get_tool("name")
        execute_tool("name", params)
    """

    def __init__(self):
        self._tools: Dict[str, Callable[..., Any]] = {}

    def register_tool(self, name: str, func: Callable[..., Any]):
        if not callable(func):
            raise ValueError("func must be callable")
        self._tools[name] = func

    def get_tool(self, name: str) -> Optional[Callable[..., Any]]:
        return self._tools.get(name)

    async def execute_tool(self, name: str, params: Dict[str, Any]) -> Any:
        func = self.get_tool(name)
        if func is None:
            raise KeyError(f"tool not found: {name}")

        # Call sync or async functions
        if inspect.iscoroutinefunction(func):
            return await func(**(params or {}))
        else:
            # run in thread if it's a blocking call
            loop = asyncio.get_running_loop()
            return await loop.run_in_executor(None, lambda: func(**(params or {})))


# single global registry instance
REGISTRY = ToolRegistry()


def register_tool(name: str, func: Callable[..., Any]):
    REGISTRY.register_tool(name, func)


def get_tool(name: str) -> Optional[Callable[..., Any]]:
    return REGISTRY.get_tool(name)


async def execute_tool(name: str, params: Dict[str, Any]) -> Any:
    return await REGISTRY.execute_tool(name, params)
