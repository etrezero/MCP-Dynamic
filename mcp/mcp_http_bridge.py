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
import inspect
import time
import logging
import re
import threading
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


class MCPPrepareRequest(BaseModel):
    """MCP 도구 모듈 사전 준비 요청 (함수는 실행하지 않음)"""
    tool: str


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


LOGICAL_ERROR_PREFIXES = ("❌", "error:", "오류 발생:", "실행 오류:")


def detect_result_error(result: Any) -> Optional[str]:
    """도구가 예외 대신 반환한 오류 문자열/객체를 실패로 승격한다."""
    if isinstance(result, dict):
        if result.get("success") is False or str(result.get("status", "")).lower() in {"error", "failed"}:
            return str(result.get("error") or result.get("message") or "도구가 실패 상태를 반환했습니다.")[:800]
        if result.get("error"):
            return str(result["error"])[:800]
    if isinstance(result, str):
        stripped = result.strip()
        lowered = stripped.lower()
        if any(stripped.startswith(prefix) or lowered.startswith(prefix) for prefix in LOGICAL_ERROR_PREFIXES):
            return stripped[:800]
    return None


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
        self._runtime: Dict[str, Dict[str, Any]] = {}
        self._execution_locks: Dict[str, asyncio.Lock] = {}
        self._probe_state: Dict[str, Dict[str, Any]] = {}
        self._module_lock = threading.RLock()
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
                    'module': None,  # lazy load
                    'module_mtime_ns': None,
                }
                self._runtime.setdefault(name, {
                    'successes': 0, 'failures': 0, 'consecutive_failures': 0,
                    'recoveries': 0, 'reloads': 0, 'last_error': None,
                    'last_success_at': None, 'last_failure_at': None,
                })
                self._execution_locks.setdefault(name, asyncio.Lock())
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
            async with self._execution_locks[name]:
                return await self._execute_python(tool_data, params)
        else:
            raise ValueError(f"지원하지 않는 실행기 타입: {executor_type}")

    async def _execute_python(self, tool_data: Dict, params: Dict[str, Any]) -> Any:
        """Python 스크립트 실행"""
        module, function_name, _ = self._load_python_module(tool_data)
        func = getattr(module, function_name)
        if inspect.iscoroutinefunction(func):
            result = await func(**(params or {}))
        else:
            # DB/파일/Office 같은 동기 도구가 FastAPI 이벤트 루프를 막지 않게 한다.
            result = await asyncio.to_thread(func, **(params or {}))
            if inspect.isawaitable(result):
                result = await result
        return result

    def _load_python_module(self, tool_data: Dict):
        with self._module_lock:
            return self._load_python_module_locked(tool_data)

    def _load_python_module_locked(self, tool_data: Dict):
        """Python 모듈과 진입 함수를 검증하고 캐시한다. 도구 함수는 호출하지 않는다."""
        defn = tool_data['definition']
        executor = defn.get('executor', {})
        executor_type = executor.get('type')
        if executor_type != 'python':
            raise ValueError(f"지원하지 않는 실행기 타입: {executor_type}")
        entry = executor.get('entry', '')
        function_name = executor.get('function', 'main')

        file_path: Path = tool_data['file_path']
        script_path = file_path.parent / entry

        if not script_path.exists():
            raise FileNotFoundError(f"스크립트 파일 없음: {script_path}")

        current_mtime = script_path.stat().st_mtime_ns
        if tool_data['module'] is not None and tool_data.get('module_mtime_ns') != current_mtime:
            tool_data['module'] = None
            name = str(defn.get('name', script_path.stem))
            self._runtime.setdefault(name, {}).setdefault('reloads', 0)
            self._runtime[name]['reloads'] += 1
            logger.info(f"🔄 [{name}] 소스 변경 감지 · 모듈 자동 리로드")

        # 모듈 로드 (mtime 기반 캐시)
        if tool_data['module'] is None:
            safe_name = re.sub(r'\W+', '_', str(defn.get('name', script_path.stem)))
            module_name = f"mcp_dynamic_{safe_name}"
            spec = importlib.util.spec_from_file_location(module_name, script_path)
            if spec is None or spec.loader is None:
                raise ImportError(f"모듈 로더 생성 실패: {script_path}")
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            tool_data['module'] = module
            tool_data['module_mtime_ns'] = current_mtime
        else:
            module = tool_data['module']

        if not hasattr(module, function_name):
            raise AttributeError(f"함수 없음: {function_name}")

        return module, function_name, script_path

    def prepare_tool(self, name: str) -> Dict[str, Any]:
        """도구 모듈만 사전 로드하여 첫 실행 지연을 줄인다."""
        tool_data = self._tools.get(name)
        if not tool_data:
            raise KeyError(f"도구를 찾을 수 없음: {name}")
        was_cached = tool_data['module'] is not None
        module, function_name, script_path = self._load_python_module(tool_data)
        return {
            'tool': name,
            'ready': True,
            'cached': was_cached,
            'module': module.__name__,
            'function': function_name,
            'source': script_path.name,
            'executed': False,
        }

    def record_success(self, name: str) -> None:
        state = self._runtime.setdefault(name, {})
        if state.get('consecutive_failures', 0) > 0:
            state['recoveries'] = state.get('recoveries', 0) + 1
        state['successes'] = state.get('successes', 0) + 1
        state['consecutive_failures'] = 0
        state['last_error'] = None
        state['last_success_at'] = datetime.now().isoformat(timespec='seconds')

    def record_failure(self, name: str, error: str) -> None:
        state = self._runtime.setdefault(name, {})
        state['failures'] = state.get('failures', 0) + 1
        state['consecutive_failures'] = state.get('consecutive_failures', 0) + 1
        state['last_error'] = str(error)[:800]
        state['last_failure_at'] = datetime.now().isoformat(timespec='seconds')

    async def run_health_checks(self) -> Dict[str, Dict[str, Any]]:
        """YAML에 health_check가 선언된 도구만 경량 점검한다."""
        checks: Dict[str, Dict[str, Any]] = {}
        for name, tool_data in self._tools.items():
            health_name = tool_data['definition'].get('executor', {}).get('health_check')
            if not health_name:
                continue
            started = time.perf_counter()
            try:
                module, _, _ = await asyncio.to_thread(self._load_python_module, tool_data)
                if not hasattr(module, health_name):
                    raise AttributeError(f"health_check 함수 없음: {health_name}")
                check = getattr(module, health_name)
                result = await check() if inspect.iscoroutinefunction(check) else await asyncio.to_thread(check)
                status = str(result.get('status', 'healthy')) if isinstance(result, dict) else 'healthy'
                checks[name] = {
                    'status': status,
                    'result': result,
                    'duration_ms': round((time.perf_counter() - started) * 1000, 2),
                }
            except Exception as error:
                checks[name] = {
                    'status': 'failed',
                    'error': f"{type(error).__name__}: {error}",
                    'duration_ms': round((time.perf_counter() - started) * 1000, 2),
                }
        self._probe_state = checks
        return checks

    def monitor_snapshot(self) -> Dict[str, Any]:
        failing = {
            name: state for name, state in self._runtime.items()
            if state.get('consecutive_failures', 0) > 0
        }
        failed_probes = {
            name: state for name, state in self._probe_state.items()
            if state.get('status') not in {'healthy', 'ok'}
        }
        loaded = sum(1 for tool in self._tools.values() if tool.get('module') is not None)
        return {
            'status': 'degraded' if failing or failed_probes else 'healthy',
            'checked_at': datetime.now().isoformat(timespec='seconds'),
            'summary': {
                'registered': len(self._tools), 'loaded': loaded,
                'runtime_failures': len(failing), 'failed_probes': len(failed_probes),
                'recoveries': sum(state.get('recoveries', 0) for state in self._runtime.values()),
                'auto_reloads': sum(state.get('reloads', 0) for state in self._runtime.values()),
            },
            'runtime_issues': failing,
            'probes': self._probe_state,
        }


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


@router.post("/prepare", response_model=MCPRunResponse)
async def prepare_tool(request: MCPPrepareRequest):
    """도구 모듈만 미리 로드한다. 도구 함수와 외부 작업은 실행하지 않는다."""
    registry = get_registry()
    start_time = time.perf_counter()
    try:
        result = await asyncio.to_thread(registry.prepare_tool, request.tool)
        duration = time.perf_counter() - start_time
        logger.info(f"⚡ [{request.tool}] 준비 완료 | {duration:.3f}s | executed=False")
        return MCPRunResponse(success=True, result=result, error=None, duration=duration)
    except KeyError as error:
        duration = time.perf_counter() - start_time
        logger.warning(f"⚠️ [{request.tool}] 준비 실패 | {duration:.3f}s | error={error}")
        return JSONResponse(status_code=404, content={
            'success': False, 'result': None, 'error': str(error), 'duration': duration
        })
    except Exception as error:
        duration = time.perf_counter() - start_time
        error_detail = f"{type(error).__name__}: {error}"
        logger.error(f"❌ [{request.tool}] 준비 실패 | {duration:.3f}s | error={error_detail}")
        return JSONResponse(status_code=400, content={
            'success': False, 'result': None, 'error': error_detail, 'duration': duration
        })


@router.get("/monitor")
async def monitor_tools(probe: bool = False):
    """실행 오류·자동복구·선언된 경량 health check 상태를 반환한다."""
    registry = get_registry()
    if probe:
        await registry.run_health_checks()
    return registry.monitor_snapshot()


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

        logical_error = detect_result_error(result)
        if logical_error:
            registry.record_failure(request.tool, logical_error)
            logger.error(f"❌ [{request.tool}] 논리 실패 | {duration:.3f}s | error={logical_error[:240]}")
            return MCPRunResponse(success=False, result=result, error=logical_error, duration=duration)

        # 실행 로그
        logger.info(f"✅ [{request.tool}] 성공 | {duration:.3f}s | params={request.params}")
        registry.record_success(request.tool)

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
        registry.record_failure(request.tool, error_detail)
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
async def get_execution_stats(max_bytes: int = 10 * 1024 * 1024):
    """
    실행 통계 조회 (로그 파일 기반).

    손상된 과거 로그 바이트가 있어도 통계 엔드포인트 자체가 실패하지 않도록
    replacement decoding을 사용한다. 대용량 로그 전체를 매 요청마다 순회하지
    않도록 기본적으로 최근 10 MiB만 집계한다.
    """
    log_file = LOG_DIR / "mcp_bridge.log"
    if not log_file.exists():
        return {"message": "로그 파일 없음", "stats": {}}

    max_bytes = max(64 * 1024, min(int(max_bytes), 100 * 1024 * 1024))
    log_bytes = log_file.stat().st_size
    start_offset = max(0, log_bytes - max_bytes)

    with open(log_file, "rb") as f:
        f.seek(start_offset)
        raw = f.read(max_bytes)

    lines = raw.decode("utf-8", errors="replace").splitlines()
    # Tail reading may start in the middle of a line; ignore that partial record.
    if start_offset and lines:
        lines = lines[1:]
    
    stats = {
        "total_calls": 0,
        "success_calls": 0,
        "error_calls": 0,
        "tool_stats": {},
        "log_bytes": log_bytes,
        "sampled_bytes": len(raw),
        "sampled_from_tail": start_offset > 0,
    }

    event_pattern = re.compile(r"(✅|❌)\s+\[([^\]]+)\]")
    for line in lines:
        match = event_pattern.search(line)
        if not match:
            continue
        marker, tool_name = match.groups()
        outcome = "success" if marker == "✅" else "error"
        stats["total_calls"] += 1
        stats[f"{outcome}_calls"] += 1
        tool = stats["tool_stats"].setdefault(tool_name, {"success": 0, "error": 0})
        tool[outcome] += 1
    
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
