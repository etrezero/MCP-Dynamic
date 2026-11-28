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
import base64
import hashlib
import importlib.util
import inspect
import time
import logging
import os
import re
import threading
import uuid
import urllib.error
import urllib.request
from pathlib import Path
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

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
MCP_SKILLS_DIR = Path(__file__).resolve().parent.parent / "mcp-dynamic-server" / "skills"
MCP_TASKS_DIR = Path(__file__).resolve().parent.parent / "jobs" / "tasks"
JEV_JUDGMENTS_DIR = Path(__file__).resolve().parent.parent / "jobs" / "judgments"
MCP_PROTOCOL_VERSION = "2026-07-28"
MCP_SKILLS_EXTENSION = "io.modelcontextprotocol/skills"
MCP_TASKS_EXTENSION = "io.modelcontextprotocol/tasks"
COVENANT_CALIBRATED_DECISIONS_EXTENSION = "com.covenant/calibrated-decisions"
if str(MCP_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(MCP_TOOLS_DIR))


# ============================================================================
# Request/Response Models
# ============================================================================

class MCPRunRequest(BaseModel):
    """MCP 도구 실행 요청"""
    tool: str
    params: Optional[Dict[str, Any]] = None
    auto_repair: bool = True
    max_retries: int = 1


class MCPPrepareRequest(BaseModel):
    """MCP 도구 모듈 사전 준비 요청 (함수는 실행하지 않음)"""
    tool: str


class MCPRepairRequest(BaseModel):
    """안전 복구 실행 요청. tool이 없으면 복구 훅이 있는 도구를 모두 점검한다."""
    tool: Optional[str] = None
    reason: Optional[str] = None


class MCPRunResponse(BaseModel):
    """MCP 도구 실행 응답"""
    success: bool
    result: Optional[Any] = None
    error: Optional[str] = None
    duration: Optional[float] = None  # 실행 시간 (초)
    recovery: Optional[Dict[str, Any]] = None
    steps: Optional[List[Dict[str, Any]]] = None


class MCPToolInfo(BaseModel):
    """도구 정보"""
    name: str
    description: str
    input_schema: Dict[str, Any]
    tags: List[str] = Field(default_factory=list)
    skills: List[str] = Field(default_factory=list)
    task_mode: str = "adaptive"
    read_only: bool = False


class MCPTaskCreateRequest(MCPRunRequest):
    """장시간 도구 실행을 내구성 Task로 위임한다."""
    skill_uri: Optional[str] = None
    ttl_ms: Optional[int] = 86_400_000
    poll_interval_ms: int = 1500


class MCPTaskUpdateRequest(BaseModel):
    input_responses: Dict[str, Any] = Field(default_factory=dict)


class MCPProtocolRequest(BaseModel):
    jsonrpc: str = "2.0"
    id: Optional[Any] = None
    method: str
    params: Dict[str, Any] = Field(default_factory=dict)


class CalibratedCandidate(BaseModel):
    """Jev에는 실행 권한 대신 최소한의 후보 설명과 코드가 계산한 사실만 전달한다."""
    id: str
    title: str
    kind: str = "api"
    description: str = ""
    tags: List[str] = Field(default_factory=list)
    safe_read: bool = False
    required_count: int = 0
    task_mode: str = "adaptive"
    skills: List[str] = Field(default_factory=list)
    heuristic_confidence: float = 0.0


class CalibratedRoutingRequest(BaseModel):
    query: str
    candidates: List[CalibratedCandidate] = Field(default_factory=list)
    context: Dict[str, Any] = Field(default_factory=dict)


class CalibratedDecisionFeedbackRequest(BaseModel):
    chosen_candidate_id: Optional[str] = None
    helpful: Optional[bool] = None
    outcome: Optional[str] = None
    correction: Optional[str] = None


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


def classify_error(error: Any) -> Dict[str, Any]:
    """오류를 사용자 조치/안전 자동복구 가능 범주로 분류한다."""
    text = str(error or "알 수 없는 오류")
    lowered = text.lower()
    if any(token in lowered for token in ("invalid_input", "필수 파라미터", "필수 mcp", "날짜는", "코드는 영문")):
        return {"category": "user_input", "repairable": False, "label": "입력값 확인 필요"}
    if any(token in lowered for token in ("data_not_found", "데이터가 없습니다", "찾을 수 없습니다")):
        return {"category": "data_not_found", "repairable": False, "label": "조회 데이터 없음"}
    if any(token in lowered for token in ("doesn't exist", "unknown column", "1146", "1054", "schema", "nav_source_unavailable", "필수 컬럼")):
        return {"category": "schema_drift", "repairable": True, "label": "데이터 구조 변경"}
    if any(token in lowered for token in ("timeout", "timed out", "connection", "temporarily", "deadlock", "503", "502", "504")):
        return {"category": "transient", "repairable": True, "label": "일시적 연결 오류"}
    if any(token in lowered for token in ("importerror", "modulenotfound", "attributeerror", "함수 없음", "모듈", "script")):
        return {"category": "module_stale", "repairable": True, "label": "도구 모듈 갱신 필요"}
    return {"category": "unknown", "repairable": False, "label": "수동 확인 필요"}


# ============================================================================
# Skills over MCP registry
# ============================================================================

class MCPSkillRegistry:
    """Agent Skills 디렉터리를 SEP-2640 Skills extension 리소스로 제공한다."""

    def __init__(self, skills_dir: Path):
        self.skills_dir = skills_dir
        self._skills: Dict[str, Dict[str, Any]] = {}
        self._resources: Dict[str, Path] = {}
        self.scan()

    @staticmethod
    def _parse_frontmatter(text: str) -> Dict[str, Any]:
        if not text.startswith("---"):
            raise ValueError("SKILL.md YAML frontmatter가 없습니다.")
        parts = text.split("---", 2)
        if len(parts) < 3:
            raise ValueError("SKILL.md frontmatter 종료 구분자가 없습니다.")
        import yaml
        frontmatter = yaml.safe_load(parts[1]) or {}
        if not frontmatter.get("name") or not frontmatter.get("description"):
            raise ValueError("skill name과 description은 필수입니다.")
        return frontmatter

    @staticmethod
    def _metadata_tools(frontmatter: Dict[str, Any]) -> List[str]:
        metadata = frontmatter.get("metadata") or {}
        raw = str(metadata.get("covenant.tools", ""))
        return [item.strip() for item in raw.split(",") if item.strip()]

    def scan(self) -> None:
        self._skills = {}
        self._resources = {}
        if not self.skills_dir.exists():
            self.skills_dir.mkdir(parents=True, exist_ok=True)
            return
        for skill_file in sorted(self.skills_dir.rglob("SKILL.md")):
            try:
                root = skill_file.parent
                raw_text = skill_file.read_text(encoding="utf-8")
                frontmatter = self._parse_frontmatter(raw_text)
                skill_name = str(frontmatter["name"])
                if root.name != skill_name:
                    raise ValueError(f"디렉터리명({root.name})과 skill name({skill_name})이 다릅니다.")
                skill_path = root.relative_to(self.skills_dir).as_posix()
                skill_uri = f"skill://{skill_path}/SKILL.md"
                resources: List[Dict[str, Any]] = []
                for file_path in sorted(path for path in root.rglob("*") if path.is_file()):
                    relative = file_path.relative_to(root).as_posix()
                    uri = f"skill://{skill_path}/{relative}"
                    data = file_path.read_bytes()
                    resources.append({
                        "uri": uri,
                        "digest": f"sha256:{hashlib.sha256(data).hexdigest()}",
                        "size": len(data),
                    })
                    self._resources[uri] = file_path
                related_tools = self._metadata_tools(frontmatter)
                metadata = frontmatter.get("metadata") or {}
                self._skills[skill_uri] = {
                    "uri": skill_uri,
                    "frontmatter": frontmatter,
                    "resources": resources,
                    "_meta": {
                        "com.covenant/relatedTools": related_tools,
                        "com.covenant/taskMode": metadata.get("covenant.task-mode", "adaptive"),
                    },
                }
                logger.info(f"📘 MCP Skill 등록: {skill_name} ({len(resources)} resources)")
            except Exception as error:
                logger.error(f"MCP Skill 로드 실패 {skill_file}: {error}")

    def list_result(self) -> Dict[str, Any]:
        return {
            "resultType": "complete",
            "skills": list(self._skills.values()),
            "ttlMs": 300_000,
            "cacheScope": "public",
        }

    def get_result(self, uri: str) -> Dict[str, Any]:
        skill = self._skills.get(uri)
        if not skill:
            raise KeyError(f"제공하지 않는 skill URI: {uri}")
        return {
            "resultType": "complete",
            "skill": skill,
            "ttlMs": 300_000,
            "cacheScope": "public",
        }

    def read_resource(self, uri: str) -> Dict[str, Any]:
        file_path = self._resources.get(uri)
        if not file_path:
            raise KeyError(f"제공하지 않는 resource URI: {uri}")
        data = file_path.read_bytes()
        suffix = file_path.suffix.lower()
        text_types = {".md": "text/markdown", ".txt": "text/plain", ".json": "application/json", ".yaml": "application/yaml", ".yml": "application/yaml"}
        mime_type = text_types.get(suffix)
        content: Dict[str, Any] = {"uri": uri, "mimeType": mime_type or "application/octet-stream"}
        if mime_type:
            content["text"] = data.decode("utf-8")
        else:
            content["blob"] = base64.b64encode(data).decode("ascii")
        return {
            "resultType": "complete",
            "contents": [content],
            "ttlMs": 300_000,
            "cacheScope": "public",
        }

    def read_directory(self, uri: str) -> Dict[str, Any]:
        normalized = uri.rstrip("/")
        prefix = f"{normalized}/"
        children: Dict[str, Dict[str, Any]] = {}
        for resource_uri, file_path in self._resources.items():
            if not resource_uri.startswith(prefix):
                continue
            remainder = resource_uri[len(prefix):]
            first = remainder.split("/", 1)[0]
            child_uri = f"{prefix}{first}"
            if "/" in remainder:
                children[first] = {"uri": child_uri, "name": first, "mimeType": "inode/directory"}
            else:
                children[first] = {
                    "uri": child_uri,
                    "name": first,
                    "mimeType": "text/markdown" if file_path.suffix.lower() == ".md" else "application/octet-stream",
                }
        return {
            "resultType": "complete",
            "resources": list(children.values()),
            "ttlMs": 300_000,
            "cacheScope": "public",
        }

    def related_to_tool(self, tool_name: str) -> List[Dict[str, Any]]:
        return [skill for skill in self._skills.values() if tool_name in skill.get("_meta", {}).get("com.covenant/relatedTools", [])]


_skill_registry: Optional[MCPSkillRegistry] = None


def get_skill_registry() -> MCPSkillRegistry:
    global _skill_registry
    if _skill_registry is None:
        _skill_registry = MCPSkillRegistry(MCP_SKILLS_DIR)
    return _skill_registry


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
        self._repair_events: List[Dict[str, Any]] = []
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
                    'repair_attempts': 0, 'repair_successes': 0,
                    'last_repair_at': None, 'last_repair_status': None,
                })
                self._execution_locks.setdefault(name, asyncio.Lock())
                print(f"[MCP Bridge] 도구 등록: {name}")

            except Exception as e:
                print(f"[MCP Bridge] 도구 로드 실패 {file_path}: {e}")

    def list_tools(self) -> List[MCPToolInfo]:
        """등록된 도구 목록"""
        tools = []
        skill_registry = get_skill_registry()
        for name, data in self._tools.items():
            defn = data['definition']
            related_skills = skill_registry.related_to_tool(name)
            configured_task_mode = defn.get('executor', {}).get('task_mode')
            skill_task_mode = related_skills[0].get('_meta', {}).get('com.covenant/taskMode') if related_skills else None
            annotations = defn.get('annotations', {}) or {}
            configured_read_only = defn.get('executor', {}).get('read_only')
            tool_tags = defn.get('tags', [])
            tools.append(MCPToolInfo(
                name=name,
                description=defn.get('description', ''),
                input_schema=defn.get('input_schema', {}),
                tags=tool_tags,
                skills=[skill['uri'] for skill in related_skills],
                task_mode=str(configured_task_mode or skill_task_mode or 'adaptive'),
                read_only=bool(annotations.get('readOnlyHint') or configured_read_only or 'read-only' in {str(tag).lower() for tag in tool_tags}),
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

    def force_reload(self, name: str) -> Dict[str, Any]:
        """캐시된 모듈만 폐기하고 현재 소스를 다시 읽는다."""
        tool_data = self._tools.get(name)
        if not tool_data:
            raise KeyError(f"도구를 찾을 수 없음: {name}")
        with self._module_lock:
            tool_data['module'] = None
            tool_data['module_mtime_ns'] = None
            state = self._runtime.setdefault(name, {})
            state['reloads'] = state.get('reloads', 0) + 1
        prepared = self.prepare_tool(name)
        prepared['forced'] = True
        return prepared

    async def _call_module_function(self, tool_data: Dict, function_name: str, context: Dict[str, Any]) -> Any:
        """복구 훅이 선언한 인자만 전달해 동기/비동기 함수를 실행한다."""
        module, _, _ = await asyncio.to_thread(self._load_python_module, tool_data)
        if not hasattr(module, function_name):
            raise AttributeError(f"함수 없음: {function_name}")
        function = getattr(module, function_name)
        signature = inspect.signature(function)
        accepts_kwargs = any(item.kind == inspect.Parameter.VAR_KEYWORD for item in signature.parameters.values())
        kwargs = context if accepts_kwargs else {key: value for key, value in context.items() if key in signature.parameters}
        result = await function(**kwargs) if inspect.iscoroutinefunction(function) else await asyncio.to_thread(function, **kwargs)
        if inspect.isawaitable(result):
            result = await result
        return result

    async def _run_health_check(self, name: str, tool_data: Dict) -> Dict[str, Any]:
        health_name = tool_data['definition'].get('executor', {}).get('health_check')
        if not health_name:
            return {'status': 'not_configured', 'result': None, 'duration_ms': 0}
        started = time.perf_counter()
        result = await self._call_module_function(tool_data, health_name, {})
        status = str(result.get('status', 'healthy')).lower() if isinstance(result, dict) else 'healthy'
        return {
            'status': status,
            'result': result,
            'duration_ms': round((time.perf_counter() - started) * 1000, 2),
        }

    def has_recovery_hook(self, name: str) -> bool:
        tool_data = self._tools.get(name) or {}
        return bool(tool_data.get('definition', {}).get('executor', {}).get('recovery_function'))

    async def repair_tool(
        self,
        name: str,
        params: Optional[Dict[str, Any]] = None,
        error: Optional[str] = None,
        category: Optional[str] = None,
        trigger: str = 'manual',
    ) -> Dict[str, Any]:
        """도구가 선언한 안전 복구 훅과 모듈 리로드를 실행하고 health check로 검증한다."""
        tool_data = self._tools.get(name)
        if not tool_data:
            raise KeyError(f"도구를 찾을 수 없음: {name}")
        event_id = uuid.uuid4().hex[:12]
        started = time.perf_counter()
        state = self._runtime.setdefault(name, {})
        state['repair_attempts'] = state.get('repair_attempts', 0) + 1
        actions: List[Dict[str, Any]] = []
        event: Dict[str, Any] = {
            'id': event_id,
            'tool': name,
            'trigger': trigger,
            'category': category or classify_error(error).get('category'),
            'status': 'repairing',
            'original_error': str(error or '')[:500] or None,
            'started_at': datetime.now().isoformat(timespec='seconds'),
            'actions': actions,
        }
        self._repair_events.insert(0, event)
        del self._repair_events[30:]

        async with self._execution_locks[name]:
            try:
                prepared = await asyncio.to_thread(self.force_reload, name)
                actions.append({'action': 'module_reload', 'status': 'completed', 'detail': prepared.get('source')})
                executor = tool_data['definition'].get('executor', {})
                recovery_name = executor.get('recovery_function')
                if recovery_name:
                    recovery_result = await self._call_module_function(tool_data, recovery_name, {
                        'error': error or '',
                        'params': params or {},
                        'category': event['category'],
                    })
                    recovery_error = detect_result_error(recovery_result)
                    actions.append({
                        'action': 'recovery_hook',
                        'status': 'failed' if recovery_error else 'completed',
                        'detail': recovery_error or recovery_result,
                    })
                    if recovery_error:
                        raise RuntimeError(recovery_error)
                probe = await self._run_health_check(name, tool_data)
                if probe['status'] not in {'healthy', 'ok', 'not_configured'}:
                    detail = probe.get('result') or probe.get('error') or probe['status']
                    actions.append({'action': 'health_verify', 'status': 'failed', 'detail': detail})
                    raise RuntimeError(f"복구 후 상태 검증 실패: {detail}")
                actions.append({'action': 'health_verify', 'status': 'completed', 'detail': probe.get('result')})
                event['status'] = 'verified'
                state['repair_successes'] = state.get('repair_successes', 0) + 1
            except Exception as repair_error:
                event['status'] = 'failed'
                event['error'] = f"{type(repair_error).__name__}: {repair_error}"[:800]
            finally:
                event['duration_ms'] = round((time.perf_counter() - started) * 1000, 2)
                event['finished_at'] = datetime.now().isoformat(timespec='seconds')
                state['last_repair_at'] = event['finished_at']
                state['last_repair_status'] = event['status']
        return event

    def mark_repair_outcome(self, event_id: str, success: bool, detail: Optional[str] = None) -> Optional[Dict[str, Any]]:
        for event in self._repair_events:
            if event.get('id') != event_id:
                continue
            event['status'] = 'recovered' if success else 'retry_failed'
            event['retry_detail'] = str(detail or '')[:500] or None
            event['finished_at'] = datetime.now().isoformat(timespec='seconds')
            state = self._runtime.setdefault(str(event.get('tool')), {})
            state['last_repair_status'] = event['status']
            return event
        return None

    def record_success(self, name: str) -> None:
        state = self._runtime.setdefault(name, {})
        if state.get('consecutive_failures', 0) > 0:
            state['recoveries'] = state.get('recoveries', 0) + 1
        state['successes'] = state.get('successes', 0) + 1
        state['consecutive_failures'] = 0
        state['last_error'] = None
        state['last_success_at'] = datetime.now().isoformat(timespec='seconds')

    def record_failure(self, name: str, error: str, category: str = 'unknown') -> None:
        state = self._runtime.setdefault(name, {})
        state['failures'] = state.get('failures', 0) + 1
        state['last_failure_at'] = datetime.now().isoformat(timespec='seconds')
        state['last_failure_category'] = category
        if category in {'user_input', 'data_not_found'}:
            state['request_issues'] = state.get('request_issues', 0) + 1
            return
        state['consecutive_failures'] = state.get('consecutive_failures', 0) + 1
        state['last_error'] = str(error)[:800]

    async def run_health_checks(self, auto_repair: bool = False) -> Dict[str, Dict[str, Any]]:
        """YAML health check를 실행하고 선택적으로 안전 복구 후 재검증한다."""
        checks: Dict[str, Dict[str, Any]] = {}
        for name, tool_data in self._tools.items():
            health_name = tool_data['definition'].get('executor', {}).get('health_check')
            if not health_name:
                continue
            try:
                probe = await self._run_health_check(name, tool_data)
                checks[name] = probe
                if auto_repair and probe['status'] not in {'healthy', 'ok'}:
                    probe_error = str((probe.get('result') or {}).get('error') if isinstance(probe.get('result'), dict) else probe.get('result') or probe['status'])
                    classification = classify_error(probe_error)
                    if classification['repairable'] or self.has_recovery_hook(name):
                        recovery = await self.repair_tool(
                            name,
                            error=probe_error,
                            category=classification['category'],
                            trigger='health_monitor',
                        )
                        if recovery['status'] == 'verified':
                            verified = await self._run_health_check(name, tool_data)
                            verified['recovery'] = recovery
                            checks[name] = verified
            except Exception as error:
                checks[name] = {
                    'status': 'failed',
                    'error': f"{type(error).__name__}: {error}",
                    'duration_ms': 0,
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
                'request_issues': sum(state.get('request_issues', 0) for state in self._runtime.values()),
                'recoveries': sum(state.get('recoveries', 0) for state in self._runtime.values()),
                'auto_reloads': sum(state.get('reloads', 0) for state in self._runtime.values()),
                'repair_attempts': sum(state.get('repair_attempts', 0) for state in self._runtime.values()),
                'repair_successes': sum(state.get('repair_successes', 0) for state in self._runtime.values()),
            },
            'runtime_issues': failing,
            'probes': self._probe_state,
            'recent_repairs': self._repair_events[:10],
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
async def monitor_tools(probe: bool = False, repair: bool = False):
    """실행 오류·복구 이력·health check를 반환하고 안전 복구를 선택 실행한다."""
    registry = get_registry()
    if probe:
        await registry.run_health_checks(auto_repair=repair)
    return registry.monitor_snapshot()


@router.post("/repair")
async def repair_tools(request: MCPRepairRequest):
    """실패 도구 또는 복구 훅이 선언된 도구를 리로드·복구·상태 검증한다."""
    registry = get_registry()
    if request.tool:
        names = [request.tool]
    else:
        snapshot = registry.monitor_snapshot()
        failing = set(snapshot.get('runtime_issues', {}))
        failing.update(name for name, probe in snapshot.get('probes', {}).items() if probe.get('status') not in {'healthy', 'ok'})
        names = sorted(failing) or sorted(
            name for name, data in registry._tools.items()
            if data['definition'].get('executor', {}).get('health_check')
            or data['definition'].get('executor', {}).get('recovery_function')
        )
    results = []
    for name in names:
        if not registry.get_tool(name):
            results.append({'tool': name, 'status': 'not_found', 'error': '도구를 찾을 수 없습니다.'})
            continue
        state = registry._runtime.get(name, {})
        error = request.reason or state.get('last_error') or '사용자 요청 안전 복구 점검'
        category = classify_error(error)['category']
        results.append(await registry.repair_tool(name, error=error, category=category, trigger='manual'))
    success = bool(results) and all(result.get('status') == 'verified' for result in results)
    return {
        'success': success,
        'message': f"{sum(result.get('status') == 'verified' for result in results)}/{len(results)}개 도구 복구 검증 완료",
        'results': results,
        'monitor': registry.monitor_snapshot(),
    }


@router.post("/run", response_model=MCPRunResponse)
async def run_tool(request: MCPRunRequest):
    """도구를 실행하고 복구 가능한 실패는 안전 복구 후 한 번 재실행한다."""
    registry = get_registry()
    started = time.perf_counter()
    steps: List[Dict[str, Any]] = [
        {'id': 'validate', 'label': '요청 확인', 'status': 'completed'},
        {'id': 'execute', 'label': '도구 실행', 'status': 'running'},
        {'id': 'verify', 'label': '결과 검증', 'status': 'waiting'},
    ]

    tool_data = registry.get_tool(request.tool)
    if not tool_data:
        logger.warning(f"⚠️ [{request.tool}] 도구 없음")
        steps[1]['status'] = 'failed'
        return MCPRunResponse(
            success=False,
            result=None,
            error=f"도구를 찾을 수 없음: {request.tool}",
            duration=time.perf_counter() - started,
            steps=steps,
        )

    result: Any = None
    execution_error: Optional[str] = None
    try:
        result = await registry.execute_tool(request.tool, request.params or {})
        execution_error = detect_result_error(result)
    except Exception as error:
        execution_error = f"{type(error).__name__}: {error}"

    if not execution_error:
        duration = time.perf_counter() - started
        steps[1]['status'] = 'completed'
        steps[2]['status'] = 'completed'
        logger.info(f"✅ [{request.tool}] 성공 | {duration:.3f}s | params={request.params}")
        registry.record_success(request.tool)
        return MCPRunResponse(success=True, result=result, error=None, duration=duration, steps=steps)

    classification = classify_error(execution_error)
    registry.record_failure(request.tool, execution_error, classification['category'])
    steps[1]['status'] = 'failed'
    steps[1]['detail'] = classification['label']
    logger.error(f"❌ [{request.tool}] 실행 실패 | category={classification['category']} | error={execution_error[:240]}")

    recovery: Optional[Dict[str, Any]] = None
    retry_limit = max(0, min(int(request.max_retries or 0), 1))
    hook_allowed = registry.has_recovery_hook(request.tool) and classification['category'] not in {'user_input', 'data_not_found'}
    should_repair = bool(request.auto_repair and retry_limit and (classification['repairable'] or hook_allowed))

    if should_repair:
        steps.append({'id': 'repair', 'label': '안전 자동수정', 'status': 'running'})
        recovery = await registry.repair_tool(
            request.tool,
            params=request.params or {},
            error=execution_error,
            category=classification['category'],
            trigger='automatic',
        )
        steps[-1]['status'] = 'completed' if recovery.get('status') == 'verified' else 'failed'
        steps[-1]['detail'] = '복구 준비 완료' if recovery.get('status') == 'verified' else recovery.get('error', '복구 실패')

        if recovery.get('status') == 'verified':
            steps.append({'id': 'retry', 'label': '자동 재실행', 'status': 'running'})
            retry_result: Any = None
            retry_error: Optional[str] = None
            try:
                retry_result = await registry.execute_tool(request.tool, request.params or {})
                retry_error = detect_result_error(retry_result)
            except Exception as error:
                retry_error = f"{type(error).__name__}: {error}"
            if not retry_error:
                result = retry_result
                steps[-1]['status'] = 'completed'
                steps[2]['status'] = 'completed'
                recovery = registry.mark_repair_outcome(recovery['id'], True, '자동 재실행 성공') or recovery
                registry.record_success(request.tool)
                duration = time.perf_counter() - started
                logger.info(f"🛠️ [{request.tool}] 자동복구 성공 | {duration:.3f}s")
                return MCPRunResponse(
                    success=True,
                    result=result,
                    error=None,
                    duration=duration,
                    recovery=recovery,
                    steps=steps,
                )
            execution_error = retry_error
            result = retry_result
            steps[-1]['status'] = 'failed'
            steps[-1]['detail'] = classify_error(retry_error)['label']
            recovery = registry.mark_repair_outcome(recovery['id'], False, retry_error) or recovery

    steps[2]['status'] = 'failed'
    steps[2]['detail'] = classification['label']
    duration = time.perf_counter() - started
    return MCPRunResponse(
        success=False,
        result=result,
        error=execution_error,
        duration=duration,
        recovery=recovery,
        steps=steps,
    )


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
# Skills over MCP + durable Tasks extension
# ============================================================================

def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _model_payload(value: Any) -> Dict[str, Any]:
    if hasattr(value, "model_dump"):
        return value.model_dump()
    if hasattr(value, "dict"):
        return value.dict()
    if isinstance(value, dict):
        return value
    return {"success": False, "result": None, "error": str(value)}


def _result_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, indent=2, default=str)


def _env_flag(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on", "enabled"}


_SENSITIVE_TEXT_PATTERNS = (
    (re.compile(r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b"), "[EMAIL]"),
    (re.compile(r"\b\d{6}\s*[- ]?\s*[1-4]\d{6}\b"), "[KOREAN_ID]"),
    (re.compile(r"(?<!\d)(?:\+?82[- ]?)?0?1[016789][- ]?\d{3,4}[- ]?\d{4}(?!\d)"), "[PHONE]"),
    (re.compile(r"(?i)\b[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\b"), "[UUID]"),
    (re.compile(r"(?i)\b(?:api[_ -]?key|token|secret|password)\s*[:=]\s*[^\s,;]+"), "[SECRET]"),
    (re.compile(r"(?i)\b(?:account|customer|client|고객|계좌)\s*(?:id|번호|코드)?\s*[:=#-]?\s*[A-Z0-9-]{7,}\b"), "[ACCOUNT_ID]"),
)


def _redact_external_text(value: Any, limit: int = 1200) -> tuple[str, int]:
    """외부 판단 서비스에는 업무 의도만 보내고 식별자·비밀값은 제거한다."""
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    redactions = 0
    for pattern, replacement in _SENSITIVE_TEXT_PATTERNS:
        text, count = pattern.subn(replacement, text)
        redactions += count
    return text[:limit], redactions


def _bounded_probability(value: Any, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if number > 1:
        number /= 100.0
    return round(max(0.0, min(number, 1.0)), 6)


class CalibratedDecisionLedger:
    """원문 대화 없이 확률·정책 버전·사용자 교정만 보관하는 로컬 감사 원장."""

    PUBLIC_FIELDS = {
        "decisionId", "createdAt", "source", "mode", "model", "selectedCandidateId",
        "suggestedCandidateId", "confidence", "suggestedConfidence", "probabilities",
        "judgments", "policy", "latencyMs", "fallbackReason", "candidateIds",
        "redactionCount", "feedback", "queryDigest",
    }

    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()

    def _path(self, decision_id: str) -> Path:
        if not re.fullmatch(r"decision_[a-f0-9]{32}", str(decision_id)):
            raise KeyError("올바르지 않은 decisionId")
        return self.root / f"{decision_id}.json"

    def write(self, record: Dict[str, Any]) -> Dict[str, Any]:
        path = self._path(record["decisionId"])
        temporary = path.with_suffix(".tmp")
        with self._lock:
            temporary.write_text(json.dumps(record, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
            temporary.replace(path)
        return self.public(record)

    def read(self, decision_id: str) -> Dict[str, Any]:
        path = self._path(decision_id)
        if not path.exists():
            raise KeyError(f"판단 기록을 찾을 수 없습니다: {decision_id}")
        with self._lock:
            return json.loads(path.read_text(encoding="utf-8"))

    def public(self, record: Dict[str, Any]) -> Dict[str, Any]:
        return {key: record[key] for key in self.PUBLIC_FIELDS if key in record}

    def list(self, limit: int = 40) -> Dict[str, Any]:
        decisions: List[Dict[str, Any]] = []
        paths = sorted(self.root.glob("decision_*.json"), key=lambda item: item.stat().st_mtime, reverse=True)
        for path in paths[:max(1, min(int(limit), 200))]:
            try:
                decisions.append(self.public(json.loads(path.read_text(encoding="utf-8"))))
            except Exception:
                continue
        return {"total": len(paths), "decisions": decisions}

    def summary(self) -> Dict[str, Any]:
        source_counts: Dict[str, int] = {}
        feedback_count = 0
        total = 0
        for path in self.root.glob("decision_*.json"):
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
                source = str(record.get("source") or "unknown")
                source_counts[source] = source_counts.get(source, 0) + 1
                feedback_count += int(bool(record.get("feedback")))
                total += 1
            except Exception:
                continue
        return {"total": total, "feedback": feedback_count, "sources": source_counts}

    def add_feedback(self, decision_id: str, feedback: CalibratedDecisionFeedbackRequest) -> Dict[str, Any]:
        record = self.read(decision_id)
        correction, correction_redactions = _redact_external_text(feedback.correction, 280)
        payload = {
            "recordedAt": _utc_now(),
            "chosenCandidateId": feedback.chosen_candidate_id,
            "helpful": feedback.helpful,
            "outcome": str(feedback.outcome or "")[:80] or None,
            "correction": correction or None,
            "correctionRedactions": correction_redactions,
        }
        record["feedback"] = {key: value for key, value in payload.items() if value is not None}
        return self.write(record)


class JevCalibratedDecisionGateway:
    """Jev는 원자적 판단만 수행하고 실행·승인·Task 선택은 코드 정책이 결정한다."""

    POLICY_VERSION = "covenant-jev-routing-v1"
    EXECUTE_THRESHOLD = 0.95
    PREWARM_THRESHOLD = 0.80
    RECOMMEND_THRESHOLD = 0.75

    def __init__(self, ledger_root: Path):
        self.ledger = CalibratedDecisionLedger(ledger_root)

    def _config(self) -> Dict[str, Any]:
        enabled = _env_flag("JEV_ENABLED", False)
        allow_external = _env_flag("JEV_ALLOW_EXTERNAL_DATA", False)
        require_zdr = _env_flag("JEV_REQUIRE_ZDR", True)
        zdr_confirmed = _env_flag("JEV_ZDR_CONFIRMED", False)
        api_key = os.getenv("TYPESAFE_API_KEY", "").strip()
        api_base = os.getenv("JEV_API_BASE", "https://api.typesafe.ai").rstrip("/")
        try:
            timeout = max(0.2, min(float(os.getenv("JEV_TIMEOUT_SECONDS", "0.65")), 3.0))
        except ValueError:
            timeout = 0.65
        secure_endpoint = api_base.startswith("https://")
        operational = bool(
            enabled and api_key and allow_external and secure_endpoint
            and (zdr_confirmed or not require_zdr)
        )
        if not enabled:
            block_reason = "JEV_ENABLED가 비활성화되어 로컬 판단을 사용합니다."
        elif not api_key:
            block_reason = "TYPESAFE_API_KEY가 없어 로컬 판단을 사용합니다."
        elif not allow_external:
            block_reason = "JEV_ALLOW_EXTERNAL_DATA 승인이 없어 외부 전송을 차단했습니다."
        elif require_zdr and not zdr_confirmed:
            block_reason = "TypeSafe ZDR 확인 전에는 외부 전송을 차단합니다."
        elif not secure_endpoint:
            block_reason = "Jev API는 HTTPS 엔드포인트만 허용합니다."
        else:
            block_reason = None
        return {
            "enabled": enabled,
            "configured": bool(api_key),
            "allowExternalData": allow_external,
            "requireZdr": require_zdr,
            "zdrConfirmed": zdr_confirmed,
            "shadow": _env_flag("JEV_SHADOW_MODE", True),
            "model": os.getenv("JEV_MODEL", "jev-latest").strip() or "jev-latest",
            "apiBase": api_base,
            "timeout": timeout,
            "operational": operational,
            "blockReason": block_reason,
        }

    def status(self) -> Dict[str, Any]:
        config = self._config()
        mode = "shadow" if config["operational"] and config["shadow"] else "active" if config["operational"] else "fallback"
        return {
            "provider": "TypeSafe AI Jev",
            "mode": mode,
            "enabled": config["enabled"],
            "configured": config["configured"],
            "operational": config["operational"],
            "externalDataApproved": config["allowExternalData"],
            "zdrConfirmed": config["zdrConfirmed"],
            "model": config["model"],
            "timeoutMs": round(config["timeout"] * 1000),
            "blockReason": config["blockReason"],
            "policy": {
                "version": self.POLICY_VERSION,
                "executeReadOnly": self.EXECUTE_THRESHOLD,
                "prewarm": self.PREWARM_THRESHOLD,
                "recommend": self.RECOMMEND_THRESHOLD,
                "mutationsAlwaysConfirm": True,
            },
            "privacy": {
                "redactionEnabled": True,
                "storesRawConversation": False,
                "externalProcessingRegion": "United States",
                "externalCallsRequireExplicitEnvApproval": True,
            },
            "ledger": self.ledger.summary(),
        }

    def _invoke_jev(self, body: Dict[str, Any], config: Dict[str, Any]) -> Dict[str, Any]:
        encoded = json.dumps(body, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            f"{config['apiBase']}/v1/systemone",
            data=encoded,
            method="POST",
            headers={
                "Authorization": f"Bearer {os.getenv('TYPESAFE_API_KEY', '').strip()}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": "Covenant-Calibrated-Decisions/1.0",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=config["timeout"]) as response:
                payload = response.read(1_048_577)
                if len(payload) > 1_048_576:
                    raise ValueError("Jev 응답이 허용 크기를 초과했습니다.")
                return json.loads(payload.decode("utf-8"))
        except urllib.error.HTTPError as error:
            raise RuntimeError(f"Jev HTTP {error.code}") from error
        except urllib.error.URLError as error:
            raise RuntimeError("Jev 연결에 실패했습니다.") from error

    def _fallback_judgments(self, query: str, candidate: CalibratedCandidate) -> Dict[str, float]:
        lowered = query.lower()
        return {
            "queryComplete": 0.86 if len(query) >= 8 or candidate.required_count == 0 else 0.68,
            "needsFreshData": 0.88 if any(token in lowered for token in ("오늘", "최신", "현재", "실시간", "latest", "current")) else 0.28,
            "needsDocumentOutput": 0.90 if any(token in lowered for token in ("보고서", "문서", "pdf", "리포트", "report")) else 0.18,
            "needsBackgroundTask": 0.86 if candidate.task_mode in {"required", "recommended", "always"} else 0.24,
        }

    def _policy(self, candidate: CalibratedCandidate, confidence: float, judgments: Dict[str, float]) -> Dict[str, Any]:
        query_complete = judgments.get("queryComplete", 1.0)
        background = judgments.get("needsBackgroundTask", 0.0) >= self.RECOMMEND_THRESHOLD
        prewarm_allowed = confidence >= self.PREWARM_THRESHOLD
        if query_complete < self.RECOMMEND_THRESHOLD:
            action, reason = "clarify", "요청 완결성이 낮아 필수 정보 한 가지를 먼저 확인합니다."
        elif not candidate.safe_read:
            action, reason = "confirm", "변경 가능 작업은 신뢰도와 관계없이 실행 직전 승인을 받습니다."
        elif background or candidate.task_mode in {"required", "recommended", "always"}:
            action, reason = "delegate_task", "장시간 작업으로 판단되어 내구성 MCP Task를 권장합니다."
        elif confidence >= self.EXECUTE_THRESHOLD and candidate.required_count == 0:
            action, reason = "execute_read_only", "고신뢰 읽기 전용 요청이며 추가 필수값이 없습니다."
        elif confidence >= self.PREWARM_THRESHOLD:
            action, reason = "prepare", "실행하지 않고 관련 Skill과 도구만 미리 준비합니다."
        elif confidence >= self.RECOMMEND_THRESHOLD:
            action, reason = "recommend", "후보 하나를 추천하고 사용자 선택을 기다립니다."
        else:
            action, reason = "clarify", "후보 간 확률이 충분히 분리되지 않아 한 가지를 확인합니다."
        return {
            "version": self.POLICY_VERSION,
            "action": action,
            "reason": reason,
            "prewarmAllowed": prewarm_allowed,
            "requiresConfirmation": not candidate.safe_read,
            "useTask": action == "delegate_task",
        }

    async def evaluate(self, request: CalibratedRoutingRequest) -> Dict[str, Any]:
        started = time.perf_counter()
        query = str(request.query or "").strip()
        candidates = list(request.candidates[:8])
        if len(query) < 2:
            raise ValueError("판단할 요청을 두 글자 이상 입력하세요.")
        if not candidates:
            raise ValueError("판단할 서비스 후보가 없습니다.")

        sanitized_query, redaction_count = _redact_external_text(query)
        heuristic_candidate = max(candidates, key=lambda item: _bounded_probability(item.heuristic_confidence))
        heuristic_confidence = _bounded_probability(heuristic_candidate.heuristic_confidence, 0.52)
        fallback_judgments = self._fallback_judgments(sanitized_query, heuristic_candidate)
        config = self._config()
        source = "local_fallback"
        fallback_reason = config["blockReason"]
        model = "covenant-local-heuristic"
        suggested_candidate = heuristic_candidate
        suggested_confidence = heuristic_confidence
        probabilities = {
            candidate.id: _bounded_probability(candidate.heuristic_confidence)
            for candidate in candidates
        }
        judgments = fallback_judgments
        usage: Dict[str, Any] = {}

        if config["operational"]:
            alias_to_candidate = {f"candidate_{index}": candidate for index, candidate in enumerate(candidates)}
            state_candidates = []
            route_criteria: Dict[str, str] = {}
            for alias, candidate in alias_to_candidate.items():
                title, title_redactions = _redact_external_text(candidate.title, 120)
                description, description_redactions = _redact_external_text(candidate.description, 240)
                redaction_count += title_redactions + description_redactions
                sanitized_tags = []
                for tag in candidate.tags[:8]:
                    sanitized_tag, tag_redactions = _redact_external_text(tag, 60)
                    redaction_count += tag_redactions
                    sanitized_tags.append(sanitized_tag)
                state_candidates.append({
                    "key": alias,
                    "title": title,
                    "description": description,
                    "tags": sanitized_tags,
                })
                route_criteria[alias] = f"Use when the request matches {title}: {description[:180]}"
            body = {
                "model": config["model"],
                "state": {"request": sanitized_query, "service_candidates": state_candidates},
                "questions": {
                    "route": {
                        "type": "choice",
                        "instructions": "Which service candidate best matches the user's requested outcome? Judge semantic fit only.",
                        "criteria": route_criteria,
                    },
                    "query_complete": {
                        "type": "noul",
                        "instructions": "Does the request contain enough intent to recommend one service without asking what outcome is wanted?",
                    },
                    "needs_fresh_data": {
                        "type": "noul",
                        "instructions": "Does satisfying the request require current or freshly retrieved data?",
                    },
                    "needs_document_output": {
                        "type": "noul",
                        "instructions": "Does the user ask for a finished document, report, spreadsheet, presentation, or PDF?",
                    },
                    "needs_background_task": {
                        "type": "noul",
                        "instructions": "Does the request describe multi-step, long-running, batch, or document-production work?",
                    },
                },
            }
            try:
                jev_response = await asyncio.wait_for(
                    asyncio.to_thread(self._invoke_jev, body, config),
                    timeout=config["timeout"] + 0.15,
                )
                answers = jev_response.get("answers") or {}
                route_answer = answers.get("route") or {}
                alias = route_answer.get("choice")
                if alias not in alias_to_candidate:
                    raise ValueError("Jev가 알 수 없는 후보를 반환했습니다.")
                suggested_candidate = alias_to_candidate[alias]
                suggested_confidence = _bounded_probability(route_answer.get("confidence"), 0.0)
                raw_probabilities = route_answer.get("probabilities") or {}
                probabilities = {
                    candidate.id: _bounded_probability(raw_probabilities.get(candidate_alias), 0.0)
                    for candidate_alias, candidate in alias_to_candidate.items()
                }
                judgments = {
                    "queryComplete": _bounded_probability((answers.get("query_complete") or {}).get("noul"), 0.5),
                    "needsFreshData": _bounded_probability((answers.get("needs_fresh_data") or {}).get("noul"), 0.5),
                    "needsDocumentOutput": _bounded_probability((answers.get("needs_document_output") or {}).get("noul"), 0.5),
                    "needsBackgroundTask": _bounded_probability((answers.get("needs_background_task") or {}).get("noul"), 0.5),
                }
                model = str(jev_response.get("model") or config["model"])
                usage = jev_response.get("usage") or {}
                source = "jev_shadow" if config["shadow"] else "jev"
                fallback_reason = None
            except Exception as error:
                fallback_reason = f"{type(error).__name__}: {error}"[:240]
                logger.warning(f"Jev 판단 폴백: {fallback_reason}")

        if source == "jev" and not config["shadow"]:
            selected_candidate = suggested_candidate
            confidence = suggested_confidence
        else:
            selected_candidate = heuristic_candidate
            confidence = heuristic_confidence

        effective_judgments = judgments if source == "jev" else fallback_judgments
        policy = self._policy(selected_candidate, confidence, effective_judgments)
        suggested_policy = self._policy(suggested_candidate, suggested_confidence, judgments)
        latency_ms = round((time.perf_counter() - started) * 1000)
        decision_id = f"decision_{uuid.uuid4().hex}"
        record = {
            "decisionId": decision_id,
            "createdAt": _utc_now(),
            "source": source,
            "mode": "shadow" if source == "jev_shadow" else "active" if source == "jev" else "fallback",
            "model": model,
            "queryDigest": f"sha256:{hashlib.sha256(query.encode('utf-8')).hexdigest()}",
            "redactionCount": redaction_count,
            "candidateIds": [candidate.id for candidate in candidates],
            "selectedCandidateId": selected_candidate.id,
            "suggestedCandidateId": suggested_candidate.id,
            "confidence": confidence,
            "suggestedConfidence": suggested_confidence,
            "probabilities": probabilities,
            "judgments": judgments,
            "policy": {**policy, "suggested": suggested_policy},
            "latencyMs": latency_ms,
            "fallbackReason": fallback_reason,
            "usage": usage,
        }
        self.ledger.write(record)
        return {
            **self.ledger.public(record),
            "provider": "TypeSafe AI Jev" if source.startswith("jev") else "Covenant local policy",
            "effectiveCandidateId": selected_candidate.id,
            "externalCall": source.startswith("jev"),
        }


class DurableMCPTaskStore:
    """작업 핸들을 먼저 영속화하고 연결 종료와 서버 재시작 후에도 조회·재개한다."""

    TERMINAL = {"completed", "failed", "cancelled"}
    PUBLIC_FIELDS = {
        "taskId", "status", "statusMessage", "createdAt", "lastUpdatedAt",
        "ttlMs", "pollIntervalMs", "inputRequests", "result", "error", "_meta",
    }

    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._running: Dict[str, asyncio.Task] = {}
        self._resume_checked = False

    def _path(self, task_id: str) -> Path:
        if not re.fullmatch(r"task_[a-f0-9]{32}", str(task_id)):
            raise KeyError("올바르지 않은 taskId")
        return self.root / f"{task_id}.json"

    def _read(self, task_id: str) -> Dict[str, Any]:
        path = self._path(task_id)
        if not path.exists():
            raise KeyError(f"Task를 찾을 수 없습니다: {task_id}")
        with self._lock, path.open("r", encoding="utf-8") as handle:
            return json.load(handle)

    def _write(self, state: Dict[str, Any]) -> None:
        path = self._path(state["taskId"])
        temporary = path.with_suffix(".tmp")
        state["lastUpdatedAt"] = _utc_now()
        with self._lock:
            temporary.write_text(json.dumps(state, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
            temporary.replace(path)

    def public(self, state: Dict[str, Any], result_type: str = "complete") -> Dict[str, Any]:
        payload = {key: state[key] for key in self.PUBLIC_FIELDS if key in state}
        payload["resultType"] = result_type
        return payload

    async def ensure_resumed(self) -> None:
        if self._resume_checked:
            return
        self._resume_checked = True
        for path in self.root.glob("task_*.json"):
            try:
                state = json.loads(path.read_text(encoding="utf-8"))
                if state.get("status") == "working" and state.get("_request"):
                    self._schedule(state["taskId"])
            except Exception as error:
                logger.error(f"Task 재개 준비 실패 {path.name}: {error}")

    def _schedule(self, task_id: str) -> None:
        running = self._running.get(task_id)
        if running and not running.done():
            return
        task = asyncio.create_task(self._execute(task_id), name=f"mcp-{task_id}")
        self._running[task_id] = task
        task.add_done_callback(lambda _: self._running.pop(task_id, None))

    async def create(self, request: MCPTaskCreateRequest) -> Dict[str, Any]:
        if not get_registry().get_tool(request.tool):
            raise KeyError(f"도구를 찾을 수 없음: {request.tool}")
        if request.skill_uri:
            get_skill_registry().get_result(request.skill_uri)
        await self.ensure_resumed()
        task_id = f"task_{uuid.uuid4().hex}"
        now = _utc_now()
        state = {
            "taskId": task_id,
            "status": "working",
            "statusMessage": "MCP 서버에 작업을 위임했습니다.",
            "createdAt": now,
            "lastUpdatedAt": now,
            "ttlMs": max(60_000, min(int(request.ttl_ms or 86_400_000), 604_800_000)),
            "pollIntervalMs": max(500, min(int(request.poll_interval_ms or 1500), 30_000)),
            "_meta": {
                "com.covenant/tool": request.tool,
                "com.covenant/skillUri": request.skill_uri,
                "com.covenant/progress": {"percent": 0, "stage": "queued"},
            },
            "_request": {
                "tool": request.tool,
                "params": request.params or {},
                "auto_repair": request.auto_repair,
                "max_retries": request.max_retries,
            },
        }
        self._write(state)
        self._schedule(task_id)
        logger.info(f"🧭 MCP Task 생성: {task_id} · {request.tool}")
        return self.public(state, result_type="task")

    async def _execute(self, task_id: str) -> None:
        try:
            state = self._read(task_id)
            if state.get("status") in self.TERMINAL:
                return
            state["statusMessage"] = "도구를 실행하고 결과를 검증하고 있습니다."
            state["_meta"]["com.covenant/progress"] = {"percent": 20, "stage": "executing"}
            self._write(state)
            request = MCPRunRequest(**state["_request"])
            response = await run_tool(request)
            payload = _model_payload(response)
            latest = self._read(task_id)
            if latest.get("status") == "cancelled":
                return
            if payload.get("success"):
                latest["status"] = "completed"
                latest["statusMessage"] = "작업이 완료되어 결과를 받을 수 있습니다."
                latest["result"] = {
                    "resultType": "complete",
                    "content": [{"type": "text", "text": _result_text(payload.get("result"))}],
                    "structuredContent": payload,
                    "isError": False,
                }
                latest.pop("error", None)
                latest["_meta"]["com.covenant/progress"] = {"percent": 100, "stage": "completed"}
            else:
                latest["status"] = "completed"
                latest["statusMessage"] = "도구가 오류 결과를 반환했습니다."
                latest["result"] = {
                    "resultType": "complete",
                    "content": [{"type": "text", "text": str(payload.get("error") or "도구 실행 실패")}],
                    "structuredContent": payload,
                    "isError": True,
                }
                latest["_meta"]["com.covenant/progress"] = {"percent": 100, "stage": "completed_with_error"}
            latest.pop("_request", None)
            self._write(latest)
        except Exception as error:
            logger.error(f"MCP Task 실행 실패 {task_id}: {error}", exc_info=True)
            try:
                state = self._read(task_id)
                if state.get("status") != "cancelled":
                    state["status"] = "failed"
                    state["statusMessage"] = "Task 실행 중 프로토콜 오류가 발생했습니다."
                    state["error"] = {"code": -32603, "message": f"{type(error).__name__}: {error}"}
                    state["_meta"]["com.covenant/progress"] = {"percent": 100, "stage": "failed"}
                    state.pop("_request", None)
                    self._write(state)
            except Exception:
                logger.exception(f"실패 Task 상태 저장 실패: {task_id}")

    async def get(self, task_id: str) -> Dict[str, Any]:
        await self.ensure_resumed()
        return self.public(self._read(task_id))

    async def cancel(self, task_id: str) -> None:
        state = self._read(task_id)
        if state.get("status") not in self.TERMINAL:
            state["status"] = "cancelled"
            state["statusMessage"] = "사용자가 Task를 취소했습니다."
            state["_meta"]["com.covenant/progress"] = {"percent": 100, "stage": "cancelled"}
            state.pop("_request", None)
            self._write(state)

    async def update(self, task_id: str, input_responses: Dict[str, Any]) -> None:
        state = self._read(task_id)
        outstanding = state.get("inputRequests") or {}
        for key in input_responses:
            outstanding.pop(key, None)
        state["inputRequests"] = outstanding
        if state.get("status") == "input_required" and not outstanding:
            state["status"] = "working"
            state["statusMessage"] = "입력을 받아 작업을 계속합니다."
            self._write(state)
            self._schedule(task_id)
        else:
            self._write(state)

    async def dashboard(self, status: str = "all", limit: int = 40) -> Dict[str, Any]:
        await self.ensure_resumed()
        tasks: List[Dict[str, Any]] = []
        for path in sorted(self.root.glob("task_*.json"), key=lambda item: item.stat().st_mtime, reverse=True):
            try:
                task = self.public(json.loads(path.read_text(encoding="utf-8")))
                if status == "all" or task.get("status") == status:
                    tasks.append(task)
            except Exception:
                continue
            if len(tasks) >= max(1, min(limit, 200)):
                break
        counts = {key: sum(task.get("status") == key for task in tasks) for key in ("working", "input_required", "completed", "failed", "cancelled")}
        return {"total": len(tasks), "counts": counts, "tasks": tasks}


_task_store: Optional[DurableMCPTaskStore] = None
_calibrated_gateway: Optional[JevCalibratedDecisionGateway] = None


def get_task_store() -> DurableMCPTaskStore:
    global _task_store
    if _task_store is None:
        _task_store = DurableMCPTaskStore(MCP_TASKS_DIR)
    return _task_store


def get_calibrated_gateway() -> JevCalibratedDecisionGateway:
    global _calibrated_gateway
    if _calibrated_gateway is None:
        _calibrated_gateway = JevCalibratedDecisionGateway(JEV_JUDGMENTS_DIR)
    return _calibrated_gateway


@router.get("/extensions")
async def get_extensions():
    """대시보드와 MCP 호스트가 사용할 확장 capability를 공개한다."""
    return {
        "protocolVersion": MCP_PROTOCOL_VERSION,
        "capabilities": {
            "resources": {},
            "tools": {},
            "extensions": {
                MCP_SKILLS_EXTENSION: {"directoryRead": True},
                MCP_TASKS_EXTENSION: {},
                COVENANT_CALIBRATED_DECISIONS_EXTENSION: {"version": "1.0"},
            },
        },
    }


@router.get("/skills")
async def list_skills():
    return get_skill_registry().list_result()


@router.get("/skills/get")
async def get_skill(uri: str):
    try:
        return get_skill_registry().get_result(uri)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error))


@router.get("/resources/read")
async def read_skill_resource(uri: str):
    try:
        return get_skill_registry().read_resource(uri)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error))


@router.get("/resources/directory/read")
async def read_skill_directory(uri: str):
    return get_skill_registry().read_directory(uri)


@router.post("/tasks")
async def create_task(request: MCPTaskCreateRequest):
    try:
        return await get_task_store().create(request)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error))


@router.get("/tasks/{task_id}")
async def get_task(task_id: str):
    try:
        return await get_task_store().get(task_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error))


@router.patch("/tasks/{task_id}")
async def update_task(task_id: str, request: MCPTaskUpdateRequest):
    try:
        await get_task_store().update(task_id, request.input_responses)
        return {"resultType": "complete"}
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error))


@router.post("/tasks/{task_id}/cancel")
async def cancel_task(task_id: str):
    try:
        await get_task_store().cancel(task_id)
        return {"resultType": "complete"}
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error))


@router.get("/task-dashboard")
async def task_dashboard(status: str = "all", limit: int = 40):
    """인증된 운영 UI 전용 목록. MCP Tasks extension 자체에는 tasks/list가 없다."""
    return await get_task_store().dashboard(status=status, limit=limit)


@router.get("/judgments/status")
async def calibrated_decision_status():
    """API 키·외부전송 승인·ZDR·Shadow 상태를 비밀값 없이 공개한다."""
    return get_calibrated_gateway().status()


@router.post("/judgments/route")
async def calibrated_route(request: CalibratedRoutingRequest):
    """Jev의 원자적 판단과 코드 정책을 결합해 서비스 준비 경로를 반환한다."""
    try:
        return await get_calibrated_gateway().evaluate(request)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))


@router.get("/judgments")
async def calibrated_decision_ledger(limit: int = 40):
    return get_calibrated_gateway().ledger.list(limit=limit)


@router.post("/judgments/{decision_id}/feedback")
async def calibrated_decision_feedback(decision_id: str, request: CalibratedDecisionFeedbackRequest):
    try:
        return get_calibrated_gateway().ledger.add_feedback(decision_id, request)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error))


def _client_has_extension(params: Dict[str, Any], extension: str) -> bool:
    meta = params.get("_meta") or {}
    capabilities = meta.get("io.modelcontextprotocol/clientCapabilities") or {}
    return extension in (capabilities.get("extensions") or {})


def _rpc_error(request_id: Any, code: int, message: str, data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    error: Dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    return {"jsonrpc": "2.0", "id": request_id, "error": error}


def _rpc_result(request_id: Any, result: Dict[str, Any]) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _tool_prefers_task(tool_data: Dict[str, Any], tool_name: str = "") -> bool:
    definition = tool_data.get("definition") or {}
    executor = definition.get("executor") or {}
    mode = str(executor.get("task_mode", "adaptive")).lower()
    if mode in {"required", "recommended", "always"}:
        return True
    if tool_name:
        skill_modes = {
            str(skill.get("_meta", {}).get("com.covenant/taskMode", "adaptive")).lower()
            for skill in get_skill_registry().related_to_tool(tool_name)
        }
        if skill_modes.intersection({"required", "recommended", "always"}):
            return True
    tags = {str(tag).lower() for tag in definition.get("tags", [])}
    return bool(tags.intersection({"report", "document", "batch", "long-running"}))


@router.post("/protocol")
async def mcp_protocol(request: MCPProtocolRequest):
    """현재 FastAPI 전송 위에 Skills/Tasks JSON-RPC 확장 계약을 제공한다."""
    method = request.method
    params = request.params or {}
    try:
        if method == "server/discover":
            return _rpc_result(request.id, {
                "resultType": "complete",
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "serverInfo": {"name": "covenant-dynamic-mcp", "version": "3.0"},
                "capabilities": {
                    "resources": {}, "tools": {},
                    "extensions": {
                        MCP_SKILLS_EXTENSION: {"directoryRead": True},
                        MCP_TASKS_EXTENSION: {},
                        COVENANT_CALIBRATED_DECISIONS_EXTENSION: {"version": "1.0"},
                    },
                },
            })
        if method in {"skills/list", "skills/get"} and not _client_has_extension(params, MCP_SKILLS_EXTENSION):
            return _rpc_error(request.id, -32021, "Missing required client capability", {
                "requiredCapabilities": {"extensions": {MCP_SKILLS_EXTENSION: {}}}
            })
        if method == "skills/list":
            return _rpc_result(request.id, get_skill_registry().list_result())
        if method == "skills/get":
            return _rpc_result(request.id, get_skill_registry().get_result(str(params.get("uri", ""))))
        if method == "resources/read":
            return _rpc_result(request.id, get_skill_registry().read_resource(str(params.get("uri", ""))))
        if method == "resources/directory/read":
            return _rpc_result(request.id, get_skill_registry().read_directory(str(params.get("uri", ""))))
        if method == "tools/list":
            tools = [tool.model_dump() if hasattr(tool, "model_dump") else tool.dict() for tool in get_registry().list_tools()]
            return _rpc_result(request.id, {"resultType": "complete", "tools": tools})
        if method in {"tasks/get", "tasks/update", "tasks/cancel"}:
            if not _client_has_extension(params, MCP_TASKS_EXTENSION):
                return _rpc_error(request.id, -32021, "Missing required client capability", {
                    "requiredCapabilities": {"extensions": {MCP_TASKS_EXTENSION: {}}}
                })
            task_id = str(params.get("taskId", ""))
            if method == "tasks/get":
                return _rpc_result(request.id, await get_task_store().get(task_id))
            if method == "tasks/update":
                await get_task_store().update(task_id, params.get("inputResponses") or {})
            else:
                await get_task_store().cancel(task_id)
            return _rpc_result(request.id, {"resultType": "complete"})
        if method == "tools/call":
            name = str(params.get("name", ""))
            tool_data = get_registry().get_tool(name)
            if not tool_data:
                return _rpc_error(request.id, -32602, f"Unknown tool: {name}")
            task_capable = _client_has_extension(params, MCP_TASKS_EXTENSION)
            related = get_skill_registry().related_to_tool(name)
            if task_capable and _tool_prefers_task(tool_data, name):
                seed = await get_task_store().create(MCPTaskCreateRequest(
                    tool=name,
                    params=params.get("arguments") or {},
                    skill_uri=related[0]["uri"] if related else None,
                ))
                return _rpc_result(request.id, seed)
            response = await run_tool(MCPRunRequest(tool=name, params=params.get("arguments") or {}))
            payload = _model_payload(response)
            return _rpc_result(request.id, {
                "resultType": "complete",
                "content": [{"type": "text", "text": _result_text(payload.get("result") if payload.get("success") else payload.get("error"))}],
                "structuredContent": payload,
                "isError": not bool(payload.get("success")),
            })
        return _rpc_error(request.id, -32601, f"Method not found: {method}")
    except KeyError as error:
        return _rpc_error(request.id, -32602, str(error))
    except Exception as error:
        logger.exception(f"MCP protocol 처리 실패: {method}")
        return _rpc_error(request.id, -32603, f"{type(error).__name__}: {error}")


# 기존 /job API는 Tasks extension으로 연결해 하위 호환을 유지한다.
@router.post("/job")
async def create_job(request: MCPTaskCreateRequest):
    task = await create_task(request)
    return {**task, "job_id": task["taskId"], "message": "MCP Task로 위임되었습니다."}


@router.get("/job/{job_id}")
async def get_job_result(job_id: str):
    task = await get_task(job_id)
    legacy_status = "pending" if task.get("status") in {"working", "input_required"} else task.get("status")
    return {**task, "job_id": job_id, "status": legacy_status}


@router.get("/jobs")
async def list_jobs(status: str = "all", limit: int = 20):
    dashboard = await get_task_store().dashboard(status="working" if status == "pending" else status, limit=limit)
    return {"total": dashboard["total"], "jobs": dashboard["tasks"], "counts": dashboard["counts"]}
