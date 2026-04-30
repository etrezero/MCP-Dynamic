"""HTTP MCP bridge using FastAPI

Provides POST /mcp/run to execute registered tools in the shared registry.

Response format always follows { success, result, error }
"""
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import Any, Dict, Optional
import asyncio

from .core.registry import get_tool, execute_tool

app = FastAPI()


class RunRequest(BaseModel):
    tool: str
    params: Optional[Dict[str, Any]] = None


class RunResponse(BaseModel):
    success: bool
    result: Optional[Any]
    error: Optional[str]


@app.post("/mcp/run", response_model=RunResponse)
async def run_tool(req: RunRequest):
    tool_name = req.tool
    params = req.params or {}

    # find tool
    tool = get_tool(tool_name)
    if tool is None:
        return RunResponse(success=False, result=None, error=f"tool not found: {tool_name}")

    try:
        # use registry executor which handles sync/async
        result = await execute_tool(tool_name, params)
        return RunResponse(success=True, result=result, error=None)
    except Exception as e:
        return RunResponse(success=False, result=None, error=str(e))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
