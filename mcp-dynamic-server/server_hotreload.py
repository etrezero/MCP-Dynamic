#!/usr/bin/env python3
"""
Dynamic MCP Tool Registry Server with Hot Reload
로컬 파일들을 MCP 도구로 동적으로 사용하는 서버 (Hot Reload 지원)

중요: STDIO 서버이므로 print() 사용 금지!

v2.0 - MCP notifications/tools/list_changed 알림 지원 추가
"""

import asyncio
import json
import logging
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler, FileSystemEvent
import yaml
import importlib.util
import threading
import re

# HTTP 프록시용
try:
    import requests as http_requests
except ImportError:
    http_requests = None

# 저레벨 MCP SDK
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent

# 로깅 설정 (STDIO 서버이므로 stderr와 파일로만 출력!)
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('mcp-dynamic-server-hotreload.log', encoding='utf-8'),
        logging.StreamHandler(sys.stderr)
    ]
)
logger = logging.getLogger(__name__)


class ToolDefinition:
    """도구 정의 클래스"""
    
    def __init__(self, name: str, description: str, input_schema: dict, 
                 executor: dict, file_path: Path, tags: List[str] = None):
        self.name = name
        self.description = description
        self.input_schema = input_schema
        self.executor = executor
        self.file_path = file_path
        self.tags = tags or []
        
    @classmethod
    def from_yaml(cls, file_path: Path) -> Optional['ToolDefinition']:
        """YAML 파일에서 도구 정의 로드"""
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                data = yaml.safe_load(f)
            
            required_fields = ['name', 'description', 'executor', 'input_schema']
            for field in required_fields:
                if field not in data:
                    logger.error(f"필수 필드 누락 in {file_path}: {field}")
                    return None
            
            return cls(
                name=data['name'],
                description=data['description'],
                input_schema=data['input_schema'],
                executor=data['executor'],
                file_path=file_path,
                tags=data.get('tags', [])
            )
        except Exception as e:
            logger.error(f"도구 파일 파싱 실패 {file_path}: {e}")
            return None
    
    @classmethod
    def from_component(cls, component: dict, endpoint: str, api_base: str = "http://localhost:8000") -> Optional['ToolDefinition']:
        """components.json 항목에서 API 엔드포인트를 도구로 변환"""
        try:
            comp_id = component.get('id', 'unknown')
            title = component.get('title', comp_id)
            service = component.get('service', '')

            # 엔드포인트에서 도구 이름 생성: /api/v1/fred-macro/gdp → fred_macro_gdp
            # {param} 형태의 경로 파라미터에서 중괄호 제거 (MCP tool name 패턴: ^[a-zA-Z0-9_-]{1,64}$)
            clean = endpoint.replace('/api/v1/', '').replace('{', '').replace('}', '').replace('/', '_').replace('-', '_').strip('_')

            # MCP 전체 이름(mcp__dynamic-tools-hotreload__ + api_xxx)이
            # 64자를 넘지 않도록 긴 세그먼트 축약
            _SEGMENT_SHORTEN = {
                'portfolio_backtest': 'portfolio_bt',
                'tdf_backtest': 'tdf_bt',
                'efficient_frontier': 'eff_frontier',
            }
            for long, short in _SEGMENT_SHORTEN.items():
                if long in clean:
                    clean = clean.replace(long, short, 1)

            tool_name = f"api_{clean}"

            # 엔드포인트의 마지막 세그먼트를 동작 설명에 사용
            last_segment = endpoint.rstrip('/').split('/')[-1]

            description = f"[{title}] {last_segment} API 호출 ({endpoint})"

            input_schema = {
                "type": "object",
                "properties": {
                    "method": {
                        "type": "string",
                        "enum": ["GET", "POST"],
                        "default": "GET",
                        "description": "HTTP 메서드"
                    },
                    "params": {
                        "type": "string",
                        "default": "",
                        "description": "쿼리 파라미터 (JSON 문자열, 예: {\"period\":\"5y\"})"
                    }
                }
            }

            executor = {
                "type": "http_proxy",
                "url": f"{api_base}{endpoint}",
                "method": "GET"
            }

            return cls(
                name=tool_name,
                description=description,
                input_schema=input_schema,
                executor=executor,
                file_path=Path("__components_json__"),
                tags=[comp_id, service, "auto-api"]
            )
        except Exception as e:
            logger.error(f"컴포넌트→도구 변환 실패 ({endpoint}): {e}")
            return None

    def to_mcp_tool(self) -> Tool:
        """MCP Tool 객체로 변환"""
        return Tool(
            name=self.name,
            description=self.description,
            inputSchema=self.input_schema
        )


class ToolExecutor:
    """도구 실행기"""
    
    @staticmethod
    async def execute(tool_def: ToolDefinition, arguments: dict) -> str:
        """도구 실행"""
        executor_type = tool_def.executor.get('type')
        
        logger.info(f"Executing tool: {tool_def.name}, type: {executor_type}")
        
        if executor_type == 'python':
            return await ToolExecutor._execute_python(tool_def, arguments)
        elif executor_type == 'javascript':
            return await ToolExecutor._execute_javascript(tool_def, arguments)
        elif executor_type == 'shell':
            return await ToolExecutor._execute_shell(tool_def, arguments)
        elif executor_type == 'http_proxy':
            return await ToolExecutor._execute_http_proxy(tool_def, arguments)
        else:
            error_msg = f"지원하지 않는 실행기 타입: {executor_type}"
            logger.error(error_msg)
            return error_msg
    
    @staticmethod
    async def _execute_python(tool_def: ToolDefinition, arguments: dict) -> str:
        """Python 스크립트 실행"""
        try:
            entry = tool_def.executor.get('entry')
            function_name = tool_def.executor.get('function', 'main')
            
            script_path = tool_def.file_path.parent / entry
            
            if not script_path.exists():
                error_msg = f"스크립트 파일을 찾을 수 없음: {script_path}"
                logger.error(error_msg)
                return error_msg
            
            spec = importlib.util.spec_from_file_location("dynamic_tool", script_path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            
            if hasattr(module, function_name):
                func = getattr(module, function_name)
                result = func(**arguments)
                
                if asyncio.iscoroutine(result):
                    result = await result
                
                logger.info(f"Tool {tool_def.name} executed successfully")
                return str(result)
            else:
                error_msg = f"함수를 찾을 수 없음: {function_name}"
                logger.error(error_msg)
                return error_msg
                
        except Exception as e:
            logger.error(f"Python 실행 오류: {e}", exc_info=True)
            return f"실행 오류: {str(e)}"
    
    @staticmethod
    async def _execute_javascript(tool_def: ToolDefinition, arguments: dict) -> str:
        """JavaScript 실행 (Node.js)"""
        try:
            entry = tool_def.executor.get('entry')
            script_path = tool_def.file_path.parent / entry
            
            if not script_path.exists():
                return f"스크립트 파일을 찾을 수 없음: {script_path}"
            
            args_json = json.dumps(arguments)
            proc = await asyncio.create_subprocess_exec(
                'node',
                str(script_path),
                args_json,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            
            stdout, stderr = await proc.communicate()
            
            if proc.returncode != 0:
                logger.error(f"JavaScript execution failed: {stderr.decode()}")
                return f"실행 오류: {stderr.decode()}"
            
            return stdout.decode()
            
        except Exception as e:
            logger.error(f"JavaScript 실행 오류: {e}")
            return f"실행 오류: {str(e)}"
    
    @staticmethod
    async def _execute_shell(tool_def: ToolDefinition, arguments: dict) -> str:
        """Shell 명령어 실행"""
        try:
            command = tool_def.executor.get('command')
            
            for key, value in arguments.items():
                command = command.replace(f"{{{key}}}", str(value))
            
            proc = await asyncio.create_subprocess_shell(
                command,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            
            stdout, stderr = await proc.communicate()
            
            if proc.returncode != 0:
                logger.error(f"Shell execution failed: {stderr.decode()}")
                return f"실행 오류: {stderr.decode()}"
            
            return stdout.decode()
            
        except Exception as e:
            logger.error(f"Shell 실행 오류: {e}")
            return f"실행 오류: {str(e)}"

    @staticmethod
    async def _execute_http_proxy(tool_def: ToolDefinition, arguments: dict) -> str:
        """FastAPI 엔드포인트 HTTP 프록시 호출"""
        if http_requests is None:
            return "오류: requests 패키지가 설치되지 않았습니다. pip install requests"
        try:
            url = tool_def.executor.get('url', '')
            method = arguments.get('method', tool_def.executor.get('method', 'GET')).upper()
            params_str = arguments.get('params', '')

            # params JSON 파싱
            params = {}
            if params_str:
                try:
                    params = json.loads(params_str) if isinstance(params_str, str) else params_str
                except json.JSONDecodeError:
                    # key=value 형태 시도
                    for pair in str(params_str).split('&'):
                        if '=' in pair:
                            k, v = pair.split('=', 1)
                            params[k.strip()] = v.strip()

            logger.info(f"[HTTP_PROXY] {method} {url} params={params}")

            if method == 'GET':
                resp = http_requests.get(url, params=params, timeout=30)
            elif method == 'POST':
                resp = http_requests.post(url, json=params, timeout=30)
            else:
                return f"지원하지 않는 HTTP 메서드: {method}"

            if resp.ok:
                try:
                    data = resp.json()
                    return json.dumps(data, ensure_ascii=False, indent=2, default=str)
                except Exception:
                    return resp.text[:5000]
            else:
                return f"HTTP {resp.status_code}: {resp.text[:500]}"

        except http_requests.exceptions.ConnectionError:
            return f"연결 실패: FastAPI 서버(localhost:8000)가 실행 중인지 확인하세요."
        except http_requests.exceptions.Timeout:
            return "요청 시간 초과 (30초)"
        except Exception as e:
            logger.error(f"HTTP 프록시 오류: {e}", exc_info=True)
            return f"HTTP 프록시 오류: {str(e)}"


class DynamicToolRegistry:
    """동적 도구 레지스트리 (Hot Reload 지원)"""
    
    def __init__(self, tools_dir: Path, server: Server):
        self.tools_dir = tools_dir
        self.server = server
        self.tools: Dict[str, ToolDefinition] = {}
        self.executor = ToolExecutor()
        self._lock = threading.Lock()
        self._event_loop: Optional[asyncio.AbstractEventLoop] = None
        
    def set_event_loop(self, loop: asyncio.AbstractEventLoop):
        """이벤트 루프 설정 (watchdog 스레드에서 비동기 알림 발송용)"""
        self._event_loop = loop
        
    def scan_tools(self):
        """tools 디렉토리 + components.json API 엔드포인트를 스캔하여 모든 도구 로드"""
        logger.info(f"도구 디렉토리 스캔: {self.tools_dir}")

        if not self.tools_dir.exists():
            logger.warning(f"도구 디렉토리가 존재하지 않음: {self.tools_dir}")
            self.tools_dir.mkdir(parents=True, exist_ok=True)
            return

        # 1) 기존 YAML 도구 스캔
        tool_files = list(self.tools_dir.rglob("*.tool.yaml")) + \
                     list(self.tools_dir.rglob("*.tool.yml"))

        logger.info(f"발견된 YAML 도구 파일: {len(tool_files)}개")

        for file_path in tool_files:
            self.load_tool(file_path, notify=False)

        # 2) components.json에서 API 엔드포인트 자동 등록
        self._scan_components_json()

    def _scan_components_json(self):
        """JSX React Vite의 components.json에서 API 엔드포인트를 MCP 도구로 자동 변환"""
        # components.json 경로 탐색
        search_paths = [
            Path(__file__).resolve().parent.parent.parent / "JSX React Vite" / "components.json",
            Path("D:/Covenant/Docker_app/JSX React Vite/components.json"),
        ]

        components_path = None
        for p in search_paths:
            if p.exists():
                components_path = p
                break

        if not components_path:
            logger.info("[COMPONENTS] components.json을 찾을 수 없음 — API 자동 등록 건너뜀")
            return

        try:
            with open(components_path, 'r', encoding='utf-8') as f:
                components = json.load(f)

            api_count = 0
            for comp in components:
                if not comp.get('hasAPI'):
                    continue

                endpoints = comp.get('apiEndpoints', [])
                if isinstance(endpoints, str):
                    endpoints = [ep.strip() for ep in endpoints.split(',') if ep.strip()]

                for endpoint in endpoints:
                    tool_def = ToolDefinition.from_component(comp, endpoint)
                    if tool_def:
                        with self._lock:
                            self.tools[tool_def.name] = tool_def
                        api_count += 1

            logger.info(f"[COMPONENTS] components.json에서 {api_count}개 API 도구 자동 등록 완료")

        except Exception as e:
            logger.error(f"[COMPONENTS] components.json 파싱 오류: {e}", exc_info=True)
    
    def load_tool(self, file_path: Path, notify: bool = True):
        """도구 파일 로드 및 등록"""
        logger.info(f"도구 로드: {file_path}")
        
        tool_def = ToolDefinition.from_yaml(file_path)
        if tool_def:
            with self._lock:
                self.tools[tool_def.name] = tool_def
            logger.info(f"[OK] 도구 등록 완료: {tool_def.name}")
            
            if notify:
                self._notify_tool_change()
        else:
            logger.error(f"[ERROR] 도구 로드 실패: {file_path}")
    
    def unload_tool(self, file_path: Path):
        """도구 제거"""
        with self._lock:
            for name, tool_def in list(self.tools.items()):
                if tool_def.file_path == file_path:
                    del self.tools[name]
                    logger.info(f"[REMOVED] 도구 제거: {name}")
                    self._notify_tool_change()
                    break
    
    def reload_tool(self, file_path: Path):
        """도구 재로드"""
        logger.info(f"[RELOAD] 도구 재로드: {file_path}")
        # 기존 도구 제거 (알림 없이)
        with self._lock:
            for name, tool_def in list(self.tools.items()):
                if tool_def.file_path == file_path:
                    del self.tools[name]
                    logger.info(f"[REMOVED for RELOAD] 도구 제거: {name}")
                    break
        # 다시 로드 (알림 포함)
        self.load_tool(file_path, notify=True)
    
    def _notify_tool_change(self):
        """도구 변경 시 MCP 클라이언트에 알림 전송"""
        tool_count = len(self.tools)
        tool_names = list(self.tools.keys())
        logger.info(f"[NOTIFY] 도구 변경 감지! 현재 {tool_count}개: {tool_names}")
        
        # MCP notifications/tools/list_changed 알림 전송
        if self._event_loop and not self._event_loop.is_closed():
            try:
                asyncio.run_coroutine_threadsafe(
                    self._send_tool_list_changed(),
                    self._event_loop
                )
                logger.info("[NOTIFY] MCP tools/list_changed 알림 전송 스케줄됨")
            except Exception as e:
                logger.error(f"[NOTIFY] 알림 전송 스케줄 실패: {e}")
        else:
            logger.warning("[NOTIFY] 이벤트 루프 없음 - 알림 전송 불가")
    
    async def _send_tool_list_changed(self):
        """MCP tools/list_changed 알림 비동기 전송"""
        try:
            # MCP SDK의 서버 세션을 통해 알림 전송
            # Server 객체의 request_context를 통해 세션에 접근
            session = self.server.request_context.session
            await session.send_tools_list_changed()
            logger.info("[NOTIFY] ✓ MCP tools/list_changed 알림 전송 완료!")
        except AttributeError:
            # request_context가 아직 없는 경우 (첫 연결 전)
            logger.warning("[NOTIFY] 아직 클라이언트 세션이 없습니다 (연결 전)")
        except Exception as e:
            logger.error(f"[NOTIFY] MCP 알림 전송 오류: {e}", exc_info=True)
    
    def get_tools(self) -> List[Tool]:
        """MCP Tool 목록 반환"""
        with self._lock:
            return [tool_def.to_mcp_tool() for tool_def in self.tools.values()]
    
    def get_tool(self, name: str) -> Optional[ToolDefinition]:
        """이름으로 도구 조회"""
        with self._lock:
            return self.tools.get(name)
    
    async def execute_tool(self, name: str, arguments: dict) -> str:
        """도구 실행"""
        tool_def = self.get_tool(name)
        if not tool_def:
            error_msg = f"도구를 찾을 수 없음: {name}"
            logger.error(error_msg)
            return error_msg
        
        return await self.executor.execute(tool_def, arguments)


class ToolFileHandler(FileSystemEventHandler):
    """파일 시스템 이벤트 핸들러 (Hot Reload)"""
    
    def __init__(self, registry: DynamicToolRegistry):
        self.registry = registry
        self._debounce_timers: Dict[str, threading.Timer] = {}
        self._debounce_lock = threading.Lock()
    
    def _debounced_action(self, path: Path, action: str):
        """디바운스: 짧은 시간 내 중복 이벤트 방지 (0.5초)"""
        key = f"{action}:{path}"
        with self._debounce_lock:
            if key in self._debounce_timers:
                self._debounce_timers[key].cancel()
            
            def do_action():
                with self._debounce_lock:
                    self._debounce_timers.pop(key, None)
                
                if action == 'load':
                    self.registry.load_tool(path)
                elif action == 'reload':
                    self.registry.reload_tool(path)
                elif action == 'unload':
                    self.registry.unload_tool(path)
            
            timer = threading.Timer(0.5, do_action)
            self._debounce_timers[key] = timer
            timer.start()
    
    def on_created(self, event: FileSystemEvent):
        if event.is_directory:
            return
        
        path = Path(event.src_path)
        if path.suffix in ['.yaml', '.yml'] and '.tool.' in path.name:
            logger.info(f"[NEW] 새 도구 파일 감지: {path}")
            self._debounced_action(path, 'load')
    
    def on_modified(self, event: FileSystemEvent):
        if event.is_directory:
            return
        
        path = Path(event.src_path)
        if path.suffix in ['.yaml', '.yml'] and '.tool.' in path.name:
            logger.info(f"[MODIFIED] 도구 파일 수정 감지: {path}")
            self._debounced_action(path, 'reload')
    
    def on_deleted(self, event: FileSystemEvent):
        if event.is_directory:
            return
        
        path = Path(event.src_path)
        if path.suffix in ['.yaml', '.yml'] and '.tool.' in path.name:
            logger.info(f"[DELETED] 도구 파일 삭제 감지: {path}")
            self._debounced_action(path, 'unload')


# 전역 레지스트리
registry: Optional[DynamicToolRegistry] = None


async def main():
    """메인 함수"""
    global registry
    
    logger.info("[START] Dynamic MCP Tool Registry Server (Hot Reload v2.0) 시작")
    
    # MCP 서버 생성
    server = Server("dynamic-tools-hotreload")
    
    # tools 디렉토리
    tools_dir = Path(__file__).parent / "tools"
    
    # 레지스트리 초기화
    registry = DynamicToolRegistry(tools_dir, server)
    
    # 이벤트 루프 설정 (watchdog 스레드에서 비동기 알림 발송용)
    loop = asyncio.get_running_loop()
    registry.set_event_loop(loop)
    
    # 초기 도구 스캔
    registry.scan_tools()
    
    # 파일 감시자 시작
    event_handler = ToolFileHandler(registry)
    observer = Observer()
    observer.schedule(event_handler, str(tools_dir), recursive=True)
    observer.start()
    logger.info(f"[WATCH] 파일 감시 시작: {tools_dir}")
    
    # MCP 핸들러 등록
    @server.list_tools()
    async def list_tools() -> List[Tool]:
        """사용 가능한 도구 목록 반환"""
        tools = registry.get_tools()
        logger.info(f"[LIST] 도구 목록 요청: {len(tools)}개 도구 - {[t.name for t in tools]}")
        return tools
    
    @server.call_tool()
    async def call_tool(name: str, arguments: dict) -> List[TextContent]:
        """도구 실행"""
        logger.info(f"[CALL] 도구 호출: {name}, 인자: {arguments}")
        
        result = await registry.execute_tool(name, arguments)
        
        return [TextContent(
            type="text",
            text=result
        )]
    
    # STDIO 서버 실행
    try:
        async with stdio_server() as (read_stream, write_stream):
            logger.info("[READY] STDIO 서버 연결됨")
            await server.run(
                read_stream,
                write_stream,
                server.create_initialization_options()
            )
    except Exception as e:
        logger.error(f"[ERROR] 서버 실행 오류: {e}", exc_info=True)
        sys.exit(1)
    finally:
        observer.stop()
        observer.join()
        logger.info("[STOP] 서버 종료")


if __name__ == "__main__":
    asyncio.run(main())
