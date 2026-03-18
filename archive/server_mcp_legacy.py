#!/usr/bin/env python3
"""
Dynamic MCP Tool Registry Server
로컬 파일들을 MCP 도구로 동적으로 사용하는 서버

중요: STDIO 서버이므로 print() 사용 금지!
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

# MCP SDK
from mcp.server.fastmcp import FastMCP

# 로깅 설정 (STDIO 서버이므로 stderr와 파일로만 출력!)
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('mcp-dynamic-server.log'),
        logging.StreamHandler(sys.stderr)  # stderr로 출력 (stdout 아님!)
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
            
            # 필수 필드 검증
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
            
            # 상대 경로를 절대 경로로 변환
            script_path = tool_def.file_path.parent / entry
            
            if not script_path.exists():
                error_msg = f"스크립트 파일을 찾을 수 없음: {script_path}"
                logger.error(error_msg)
                return error_msg
            
            logger.debug(f"Loading Python module: {script_path}")
            
            # 동적으로 모듈 로드
            spec = importlib.util.spec_from_file_location("dynamic_tool", script_path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            
            # 함수 호출
            if hasattr(module, function_name):
                func = getattr(module, function_name)
                result = func(**arguments)
                
                # 비동기 함수인 경우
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
            
            # Node.js로 실행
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
            
            # 인자 치환
            for key, value in arguments.items():
                command = command.replace(f"{{{key}}}", str(value))
            
            logger.debug(f"Executing shell command: {command}")
            
            # 명령어 실행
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


class ToolRegistry:
    """도구 레지스트리 - 도구 관리"""
    
    def __init__(self, tools_dir: Path):
        self.tools_dir = tools_dir
        self.tools: Dict[str, ToolDefinition] = {}
        self.executor = ToolExecutor()
        
    def scan_tools(self):
        """tools 디렉토리를 스캔하여 모든 도구 로드"""
        logger.info(f"도구 디렉토리 스캔: {self.tools_dir}")
        
        if not self.tools_dir.exists():
            logger.warning(f"도구 디렉토리가 존재하지 않음: {self.tools_dir}")
            self.tools_dir.mkdir(parents=True, exist_ok=True)
            return
        
        # .tool.yaml, .tool.yml 파일 찾기
        tool_files = list(self.tools_dir.rglob("*.tool.yaml")) + \
                     list(self.tools_dir.rglob("*.tool.yml"))
        
        logger.info(f"발견된 도구 파일: {len(tool_files)}개")
        
        for file_path in tool_files:
            self.load_tool(file_path)
    
    def load_tool(self, file_path: Path):
        """도구 파일 로드 및 등록"""
        logger.info(f"도구 로드: {file_path}")
        
        tool_def = ToolDefinition.from_yaml(file_path)
        if tool_def:
            self.tools[tool_def.name] = tool_def
            logger.info(f"도구 등록 완료: {tool_def.name}")
        else:
            logger.error(f"도구 로드 실패: {file_path}")
    
    def unload_tool(self, file_path: Path):
        """도구 제거"""
        # 파일 경로로 도구 찾기
        for name, tool_def in list(self.tools.items()):
            if tool_def.file_path == file_path:
                del self.tools[name]
                logger.info(f"도구 제거: {name}")
                break
    
    def get_tools(self) -> Dict[str, ToolDefinition]:
        """모든 도구 반환"""
        return self.tools
    
    def get_tool(self, name: str) -> Optional[ToolDefinition]:
        """이름으로 도구 조회"""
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
    """파일 시스템 이벤트 핸들러"""
    
    def __init__(self, registry: ToolRegistry):
        self.registry = registry
    
    def on_created(self, event: FileSystemEvent):
        if event.is_directory:
            return
        
        path = Path(event.src_path)
        if path.suffix in ['.yaml', '.yml'] and '.tool.' in path.name:
            logger.info(f"새 도구 파일 감지: {path}")
            self.registry.load_tool(path)
    
    def on_modified(self, event: FileSystemEvent):
        if event.is_directory:
            return
        
        path = Path(event.src_path)
        if path.suffix in ['.yaml', '.yml'] and '.tool.' in path.name:
            logger.info(f"도구 파일 수정 감지: {path}")
            self.registry.unload_tool(path)
            self.registry.load_tool(path)
    
    def on_deleted(self, event: FileSystemEvent):
        if event.is_directory:
            return
        
        path = Path(event.src_path)
        if path.suffix in ['.yaml', '.yml'] and '.tool.' in path.name:
            logger.info(f"도구 파일 삭제 감지: {path}")
            self.registry.unload_tool(path)


# FastMCP 서버 초기화
mcp = FastMCP("dynamic-tools")

# 전역 레지스트리
registry: Optional[ToolRegistry] = None


def register_dynamic_tool(tool_name: str, tool_def: ToolDefinition):
    """FastMCP에 동적으로 도구 등록"""
    
    # 클로저로 tool_def를 캡처
    def make_tool_func(td: ToolDefinition):
        async def tool_func(**kwargs) -> str:
            """동적 생성된 도구 함수"""
            return await registry.execute_tool(td.name, kwargs)
        return tool_func
    
    tool_func = make_tool_func(tool_def)
    
    # 함수에 메타데이터 추가
    tool_func.__name__ = tool_name
    tool_func.__doc__ = tool_def.description
    
    # FastMCP에 등록
    mcp.tool()(tool_func)
    logger.info(f"FastMCP에 도구 등록: {tool_name}")


def setup_registry():
    """레지스트리 초기화 및 도구 등록"""
    global registry
    
    logger.info("Dynamic MCP Tool Registry Server 초기화")
    
    # 현재 디렉토리 기준 tools 폴더
    tools_dir = Path(__file__).parent / "tools"
    
    # 레지스트리 초기화
    registry = ToolRegistry(tools_dir)
    registry.scan_tools()
    
    logger.info(f"발견된 도구 수: {len(registry.get_tools())}")
    
    # 동적으로 도구 등록 (서버 시작 전에 실행)
    for tool_name, tool_def in registry.get_tools().items():
        register_dynamic_tool(tool_name, tool_def)
    
    # 파일 감시자는 실행 시간 도구 추가를 위해 나중에 시작
    # (현재 FastMCP는 실행 중 도구 추가를 지원하지 않으므로 주석 처리)
    # event_handler = ToolFileHandler(registry)
    # observer = Observer()
    # observer.schedule(event_handler, str(tools_dir), recursive=True)
    # observer.start()
    # logger.info(f"파일 감시 시작: {tools_dir}")


# 레지스트리 초기화 (서버 객체 생성 후, run() 전에 실행)
setup_registry()


def main():
    """메인 함수"""
    try:
        logger.info("MCP 서버 시작 (STDIO)")
        
        # FastMCP 서버 실행
        mcp.run(transport="stdio")
        
    except Exception as e:
        logger.error(f"서버 실행 오류: {e}", exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
