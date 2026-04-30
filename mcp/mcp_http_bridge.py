# -*- coding: utf-8 -*-
"""
MCP HTTP Bridge - FastAPI Router for /mcp/* endpoints
======================================================
ChatGPT/GPTs 및 웹 UI에서 MCP 도구를 HTTP로 호출할 수 있게 해주는 브릿지

기존 MCP stdio 서버(Claude Desktop용)와 동일한 Tool Registry를 공유하여
로직 중복 없이 HTTP 인터페이스만 추가

Response format:
{
    "success": true | false,
    "result": any,
    "error": null | string,
    "duration": float (seconds)
}
"""
import sys
import json
import asyncio
import importlib.util
import time
import logging
from pathlib import Path
from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel

# 로그 디렉토리 설정
LOG_DIR = Path(__file__).resolve().parent.parent / "logs"
LOG_DIR.mkdir(exist_ok=True)

# 로깅 설정 (콘솔 + 파일)
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S',
    handlers=[
        logging.StreamHandler(),  # 콘솔 출력
        logging.FileHandler(LOG_DIR / "mcp_bridge.log", encoding='utf-8')  # 파일 저장
    ]
)
logger = logging.getLogger("mcp_bridge")

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse

# MCP Dynamic Server tools 경로 추가
MCP_TOOLS_DIR = Path(__file__).resolve().parent.parent / "mcp-dynamic-server" / "tools"
if str(MCP_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(MCP_TOOLS_DIR))


# ============================================================================
# Request/Response Models
# ============================================================================

class MCPRunRequest(BaseModel):
    """MCP 도구 실행 요청"""
    tool: str
    params: Optional[Dict[str, Any]] = None


class MCPRunResponse(BaseModel):
    """MCP 도구 실행 응답"""
    success: bool
    result: Optional[Any] = None
    error: Optional[str] = None
    duration: Optional[float] = None  # 실행 시간 (초)


class MCPToolInfo(BaseModel):
    """도구 정보"""
    name: str
    description: str
    input_schema: Dict[str, Any]
    tags: List[str] = []


# ============================================================================
# Tool Registry (Lightweight version for HTTP bridge)
# ============================================================================

class HTTPToolRegistry:
    """
    HTTP 브릿지용 도구 레지스트리
    mcp-dynamic-server/tools/*.tool.yaml 파일들을 스캔하여 로드
    """

    def __init__(self, tools_dir: Path):
        self.tools_dir = tools_dir
        self._tools: Dict[str, Dict] = {}  # name -> {definition, module}
        self._scan_tools()

    def _scan_tools(self):
        """tools 디렉토리 스캔"""
        if not self.tools_dir.exists():
            print(f"[MCP Bridge] 도구 디렉토리 없음: {self.tools_dir}")
            return

        import yaml
        tool_files = list(self.tools_dir.glob("*.tool.yaml")) + \
                     list(self.tools_dir.glob("*.tool.yml"))

        for file_path in tool_files:
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    data = yaml.safe_load(f)

                name = data.get('name')
                if not name:
                    continue

                self._tools[name] = {
                    'definition': data,
                    'file_path': file_path,
                    'module': None  # lazy load
                }
                print(f"[MCP Bridge] 도구 등록: {name}")

            except Exception as e:
                print(f"[MCP Bridge] 도구 로드 실패 {file_path}: {e}")

    def list_tools(self) -> List[MCPToolInfo]:
        """등록된 도구 목록"""
        tools = []
        for name, data in self._tools.items():
            defn = data['definition']
            tools.append(MCPToolInfo(
                name=name,
                description=defn.get('description', ''),
                input_schema=defn.get('input_schema', {}),
                tags=defn.get('tags', [])
            ))
        return tools

    def get_tool(self, name: str) -> Optional[Dict]:
        """도구 정보 조회"""
        return self._tools.get(name)

    async def execute_tool(self, name: str, params: Dict[str, Any]) -> Any:
        """도구 실행"""
        tool_data = self._tools.get(name)
        if not tool_data:
            raise KeyError(f"도구를 찾을 수 없음: {name}")

        defn = tool_data['definition']
        executor = defn.get('executor', {})
        executor_type = executor.get('type')

        if executor_type == 'python':
            return await self._execute_python(tool_data, params)
        else:
            raise ValueError(f"지원하지 않는 실행기 타입: {executor_type}")

    async def _execute_python(self, tool_data: Dict, params: Dict[str, Any]) -> Any:
        """Python 스크립트 실행"""
        defn = tool_data['definition']
        executor = defn.get('executor', {})
        entry = executor.get('entry', '')
        function_name = executor.get('function', 'main')

        file_path: Path = tool_data['file_path']
        script_path = file_path.parent / entry

        if not script_path.exists():
            raise FileNotFoundError(f"스크립트 파일 없음: {script_path}")

        # 모듈 로드 (캐시)
        if tool_data['module'] is None:
            spec = importlib.util.spec_from_file_location("dynamic_tool", script_path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            tool_data['module'] = module
        else:
            module = tool_data['module']

        if not hasattr(module, function_name):
            raise AttributeError(f"함수 없음: {function_name}")

        func = getattr(module, function_name)
        result = func(**(params or {}))

        if asyncio.iscoroutine(result):
            result = await result

        return result


# ============================================================================
# Global Registry Instance
# ============================================================================

_registry: Optional[HTTPToolRegistry] = None


def get_registry() -> HTTPToolRegistry:
    global _registry
    if _registry is None:
        _registry = HTTPToolRegistry(MCP_TOOLS_DIR)
    return _registry


# ============================================================================
# FastAPI Router
# ============================================================================

router = APIRouter(prefix="/mcp", tags=["MCP Bridge"])


@router.get("/tools", response_model=List[MCPToolInfo])
async def list_tools():
    """
    등록된 MCP 도구 목록 조회
    
    Returns:
        List[MCPToolInfo]: 도구 목록
    """
    registry = get_registry()
    return registry.list_tools()


@router.post("/run", response_model=MCPRunResponse)
async def run_tool(request: MCPRunRequest):
    """
    MCP 도구 실행
    
    Request:
        {
            "tool": "run_fund_report",
            "params": {"fund_code": "ABC123", ...}
        }
    
    Response:
        {
            "success": true,
            "result": {...},
            "error": null
        }
    """
    registry = get_registry()
    start_time = time.time()

    # 도구 존재 확인
    tool_data = registry.get_tool(request.tool)
    if not tool_data:
        logger.warning(f"⚠️ [{request.tool}] 도구 없음")
        return MCPRunResponse(
            success=False,
            result=None,
            error=f"도구를 찾을 수 없음: {request.tool}",
            duration=time.time() - start_time
        )

    try:
        start_time = time.time()
        result = await registry.execute_tool(request.tool, request.params or {})
        duration = time.time() - start_time

        # 실행 로그
        logger.info(f"✅ [{request.tool}] 성공 | {duration:.3f}s | params={request.params}")

        # 결과가 문자열이 아니면 JSON 직렬화 시도
        if isinstance(result, str):
            return MCPRunResponse(success=True, result=result, error=None, duration=duration)
        else:
            try:
                # dict, list 등은 그대로 반환
                return MCPRunResponse(success=True, result=result, error=None, duration=duration)
            except Exception:
                return MCPRunResponse(success=True, result=str(result), error=None, duration=duration)

    except Exception as e:
        import traceback
        duration = time.time() - start_time
        error_detail = f"{type(e).__name__}: {str(e)}"
        
        # 오류 로그
        logger.error(f"❌ [{request.tool}] 실패 | {duration:.3f}s | error={error_detail}")
        traceback.print_exc()
        
        return MCPRunResponse(success=False, result=None, error=error_detail, duration=duration)


@router.get("/tool/{tool_name}", response_model=MCPToolInfo)
async def get_tool_info(tool_name: str):
    """
    특정 도구 정보 조회
    """
    registry = get_registry()
    tool_data = registry.get_tool(tool_name)

    if not tool_data:
        raise HTTPException(status_code=404, detail=f"도구를 찾을 수 없음: {tool_name}")

    defn = tool_data['definition']
    return MCPToolInfo(
        name=tool_name,
        description=defn.get('description', ''),
        input_schema=defn.get('input_schema', {}),
        tags=defn.get('tags', [])
    )


@router.post("/reload")
async def reload_tools():
    """
    도구 목록 새로고침
    """
    global _registry
    _registry = HTTPToolRegistry(MCP_TOOLS_DIR)
    tools = _registry.list_tools()
    logger.info(f"🔄 도구 리로드: {len(tools)}개")
    return {
        "success": True,
        "message": f"{len(tools)}개 도구 리로드 완료",
        "tools": [t.name for t in tools]
    }


@router.get("/logs")
async def get_execution_logs(lines: int = 100):
    """
    최근 실행 로그 조회
    
    Args:
        lines: 조회할 로그 라인 수 (기본: 100)
    """
    log_file = LOG_DIR / "mcp_bridge.log"
    if not log_file.exists():
        return {"logs": [], "message": "로그 파일 없음"}
    
    with open(log_file, 'r', encoding='utf-8') as f:
        all_lines = f.readlines()
        recent_lines = all_lines[-lines:] if len(all_lines) > lines else all_lines
    
    return {
        "total_lines": len(all_lines),
        "returned_lines": len(recent_lines),
        "logs": [line.strip() for line in recent_lines]
    }


@router.get("/stats")
async def get_execution_stats():
    """
    실행 통계 조회 (로그 파일 기반)
    """
    log_file = LOG_DIR / "mcp_bridge.log"
    if not log_file.exists():
        return {"message": "로그 파일 없음", "stats": {}}
    
    stats = {
        "total_calls": 0,
        "success_calls": 0,
        "error_calls": 0,
        "tool_stats": {}
    }
    
    with open(log_file, 'r', encoding='utf-8') as f:
        for line in f:
            if "✅" in line:
                stats["success_calls"] += 1
                stats["total_calls"] += 1
                # 도구별 통계
                if "[" in line and "]" in line:
                    tool_name = line.split("[")[1].split("]")[0]
                    if tool_name not in stats["tool_stats"]:
                        stats["tool_stats"][tool_name] = {"success": 0, "error": 0}
                    stats["tool_stats"][tool_name]["success"] += 1
            elif "❌" in line:
                stats["error_calls"] += 1
                stats["total_calls"] += 1
                if "[" in line and "]" in line:
                    tool_name = line.split("[")[1].split("]")[0]
                    if tool_name not in stats["tool_stats"]:
                        stats["tool_stats"][tool_name] = {"success": 0, "error": 0}
                    stats["tool_stats"][tool_name]["error"] += 1
    
    stats["success_rate"] = f"{(stats['success_calls'] / stats['total_calls'] * 100):.1f}%" if stats["total_calls"] > 0 else "N/A"
    
    return stats


# ============================================================================
# Job Queue Endpoints (GPTs 비동기 통신용)
# ============================================================================

JOB_DIR = Path(__file__).resolve().parent.parent / "jobs"


class JobRequest(BaseModel):
    """Job 생성 요청"""
    tool: str
    params: Optional[Dict[str, Any]] = None


class JobResponse(BaseModel):
    """Job 응답"""
    job_id: str
    status: str
    message: Optional[str] = None


@router.post("/job", response_model=JobResponse)
async def create_job(request: JobRequest):
    """
    비동기 Job 생성 (GPTs용)
    
    GPTs가 직접 호출할 수 없는 환경에서 Job Queue 방식으로 동작합니다.
    로컬 Worker가 주기적으로 폴링하여 실행합니다.
    """
    import uuid
    
    pending_dir = JOB_DIR / "pending"
    pending_dir.mkdir(parents=True, exist_ok=True)
    
    job_id = f"job_{uuid.uuid4().hex[:12]}"
    job = {
        'id': job_id,
        'tool': request.tool,
        'params': request.params or {},
        'created_at': datetime.now().isoformat(),
        'status': 'pending'
    }
    
    job_file = pending_dir / f"{job_id}.json"
    with open(job_file, 'w', encoding='utf-8') as f:
        json.dump(job, f, ensure_ascii=False, indent=2)
    
    logger.info(f"📝 Job 생성: {job_id} - {request.tool}")
    
    return JobResponse(
        job_id=job_id,
        status="pending",
        message=f"Job이 생성되었습니다. GET /mcp/job/{job_id} 로 결과를 확인하세요."
    )


@router.get("/job/{job_id}")
async def get_job_result(job_id: str):
    """
    Job 결과 조회
    
    Returns:
        - pending: 아직 처리 중
        - completed: 처리 완료 (result 포함)
        - failed: 처리 실패 (error 포함)
        - not_found: Job 없음
    """
    # completed 확인
    completed_file = JOB_DIR / "completed" / f"{job_id}.json"
    if completed_file.exists():
        with open(completed_file, 'r', encoding='utf-8') as f:
            return json.load(f)
    
    # pending 확인
    pending_file = JOB_DIR / "pending" / f"{job_id}.json"
    if pending_file.exists():
        with open(pending_file, 'r', encoding='utf-8') as f:
            job = json.load(f)
            return {
                'job_id': job_id,
                'status': 'pending',
                'message': '아직 처리 중입니다. 잠시 후 다시 확인하세요.',
                'tool': job.get('tool'),
                'created_at': job.get('created_at')
            }
    
    return {
        'job_id': job_id,
        'status': 'not_found',
        'message': 'Job을 찾을 수 없습니다.'
    }


@router.get("/jobs")
async def list_jobs(status: str = "all", limit: int = 20):
    """
    Job 목록 조회
    
    Args:
        status: all, pending, completed
        limit: 최대 개수
    """
    jobs = []
    
    if status in ("all", "pending"):
        pending_dir = JOB_DIR / "pending"
        if pending_dir.exists():
            for f in list(pending_dir.glob("*.json"))[:limit]:
                with open(f, 'r', encoding='utf-8') as fp:
                    job = json.load(fp)
                    job['status'] = 'pending'
                    jobs.append(job)
    
    if status in ("all", "completed"):
        completed_dir = JOB_DIR / "completed"
        if completed_dir.exists():
            for f in sorted(completed_dir.glob("*.json"), reverse=True)[:limit]:
                with open(f, 'r', encoding='utf-8') as fp:
                    jobs.append(json.load(fp))
    
    return {
        'total': len(jobs),
        'jobs': jobs[:limit]
    }
