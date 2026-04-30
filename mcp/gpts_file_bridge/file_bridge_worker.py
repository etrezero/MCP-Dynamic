"""
GPTs File Bridge Worker
=======================
파일 기반 명령 전달 시스템 - GPTs ↔ 로컬 API 연결

사용법:
1. OneDrive/Google Drive 동기화 폴더를 watch_dir로 설정
2. GPTs가 명령 JSON 파일을 업로드
3. Worker가 파일 감지 → API 호출 → 결과 파일 생성
4. GPTs가 결과 파일 읽기

명령 파일 형식 (command_*.json):
{
    "id": "unique_id",
    "endpoint": "/api/v1/fred-macro/indicators/key",
    "method": "GET",
    "params": {},
    "body": {}
}

결과 파일 형식 (result_*.json):
{
    "id": "unique_id",
    "success": true,
    "data": {...},
    "error": null,
    "executed_at": "2026-03-27T10:00:00"
}
"""

import os
import sys
import json
import time
import asyncio
import aiohttp
import argparse
from datetime import datetime
from pathlib import Path
from typing import Optional, Dict, Any
import logging

# 로깅 설정
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler('file_bridge.log', encoding='utf-8')
    ]
)
logger = logging.getLogger(__name__)

# 설정
DEFAULT_API_BASE = "http://localhost:8000"
POLL_INTERVAL = 2  # 초
PROCESSED_DIR = "processed"
RESULTS_DIR = "results"


class FileBridgeWorker:
    """파일 기반 GPTs-API 브릿지 워커"""
    
    def __init__(self, watch_dir: str, api_base: str = DEFAULT_API_BASE):
        self.watch_dir = Path(watch_dir)
        self.api_base = api_base
        self.processed_dir = self.watch_dir / PROCESSED_DIR
        self.results_dir = self.watch_dir / RESULTS_DIR
        self.processed_files: set = set()
        
        # 디렉토리 생성
        self.watch_dir.mkdir(parents=True, exist_ok=True)
        self.processed_dir.mkdir(exist_ok=True)
        self.results_dir.mkdir(exist_ok=True)
        
        logger.info(f"Worker initialized")
        logger.info(f"  Watch dir: {self.watch_dir}")
        logger.info(f"  API base: {self.api_base}")
    
    def find_command_files(self) -> list[Path]:
        """새 명령 파일 찾기"""
        files = []
        for f in self.watch_dir.glob("command_*.json"):
            if f.name not in self.processed_files:
                files.append(f)
        return sorted(files, key=lambda x: x.stat().st_mtime)
    
    async def execute_command(self, cmd: Dict[str, Any]) -> Dict[str, Any]:
        """API 호출 실행"""
        endpoint = cmd.get("endpoint", "")
        method = cmd.get("method", "GET").upper()
        params = cmd.get("params", {})
        body = cmd.get("body", {})
        
        url = f"{self.api_base}{endpoint}"
        
        try:
            async with aiohttp.ClientSession() as session:
                start_time = time.time()
                
                if method == "GET":
                    async with session.get(url, params=params) as resp:
                        data = await resp.json()
                        status = resp.status
                elif method == "POST":
                    async with session.post(url, json=body, params=params) as resp:
                        data = await resp.json()
                        status = resp.status
                elif method == "PUT":
                    async with session.put(url, json=body, params=params) as resp:
                        data = await resp.json()
                        status = resp.status
                elif method == "DELETE":
                    async with session.delete(url, params=params) as resp:
                        data = await resp.json()
                        status = resp.status
                else:
                    return {
                        "success": False,
                        "error": f"Unsupported method: {method}",
                        "data": None
                    }
                
                duration = time.time() - start_time
                
                return {
                    "success": status < 400,
                    "status_code": status,
                    "data": data,
                    "duration": round(duration, 3),
                    "error": None if status < 400 else f"HTTP {status}"
                }
                
        except aiohttp.ClientError as e:
            return {
                "success": False,
                "error": f"Connection error: {str(e)}",
                "data": None
            }
        except Exception as e:
            return {
                "success": False,
                "error": str(e),
                "data": None
            }
    
    async def process_file(self, file_path: Path) -> None:
        """명령 파일 처리"""
        logger.info(f"Processing: {file_path.name}")
        
        try:
            # 명령 파일 읽기
            with open(file_path, 'r', encoding='utf-8') as f:
                cmd = json.load(f)
            
            cmd_id = cmd.get("id", file_path.stem.replace("command_", ""))
            
            # API 호출
            result = await self.execute_command(cmd)
            
            # 결과 파일 생성
            result_data = {
                "id": cmd_id,
                "command": {
                    "endpoint": cmd.get("endpoint"),
                    "method": cmd.get("method", "GET")
                },
                **result,
                "executed_at": datetime.now().isoformat()
            }
            
            result_file = self.results_dir / f"result_{cmd_id}.json"
            with open(result_file, 'w', encoding='utf-8') as f:
                json.dump(result_data, f, ensure_ascii=False, indent=2, default=str)
            
            logger.info(f"Result saved: {result_file.name} (success={result['success']})")
            
            # 처리된 파일 이동
            processed_file = self.processed_dir / file_path.name
            file_path.rename(processed_file)
            self.processed_files.add(file_path.name)
            
        except json.JSONDecodeError as e:
            logger.error(f"Invalid JSON in {file_path.name}: {e}")
            # 잘못된 파일도 이동
            error_file = self.processed_dir / f"error_{file_path.name}"
            file_path.rename(error_file)
        except Exception as e:
            logger.error(f"Error processing {file_path.name}: {e}")
    
    async def run(self) -> None:
        """메인 루프"""
        logger.info("=" * 50)
        logger.info("GPTs File Bridge Worker Started")
        logger.info("=" * 50)
        logger.info(f"Watching: {self.watch_dir}")
        logger.info(f"Poll interval: {POLL_INTERVAL}s")
        logger.info("Press Ctrl+C to stop")
        logger.info("")
        
        # 상태 파일 생성
        status_file = self.watch_dir / "worker_status.json"
        with open(status_file, 'w', encoding='utf-8') as f:
            json.dump({
                "status": "running",
                "started_at": datetime.now().isoformat(),
                "watch_dir": str(self.watch_dir),
                "api_base": self.api_base
            }, f, indent=2)
        
        try:
            while True:
                # 새 명령 파일 확인
                files = self.find_command_files()
                
                for file_path in files:
                    await self.process_file(file_path)
                
                await asyncio.sleep(POLL_INTERVAL)
                
        except KeyboardInterrupt:
            logger.info("\nWorker stopped by user")
        finally:
            # 상태 업데이트
            with open(status_file, 'w', encoding='utf-8') as f:
                json.dump({
                    "status": "stopped",
                    "stopped_at": datetime.now().isoformat()
                }, f, indent=2)


def create_sample_command(watch_dir: str) -> None:
    """샘플 명령 파일 생성"""
    watch_path = Path(watch_dir)
    watch_path.mkdir(parents=True, exist_ok=True)
    
    # 샘플 1: 거시경제 지표 조회
    sample1 = {
        "id": "test_001",
        "endpoint": "/api/v1/fred-macro/indicators/key",
        "method": "GET",
        "params": {}
    }
    
    # 샘플 2: MCP 도구 목록
    sample2 = {
        "id": "test_002", 
        "endpoint": "/mcp/tools",
        "method": "GET",
        "params": {}
    }
    
    # 샘플 3: Health check
    sample3 = {
        "id": "test_003",
        "endpoint": "/health",
        "method": "GET",
        "params": {}
    }
    
    for i, sample in enumerate([sample1, sample2, sample3], 1):
        file_path = watch_path / f"command_{sample['id']}.json"
        with open(file_path, 'w', encoding='utf-8') as f:
            json.dump(sample, f, indent=2)
        print(f"Created: {file_path}")
    
    print(f"\nSample commands created in: {watch_path}")
    print("Run worker to process them:")
    print(f"  python file_bridge_worker.py --watch \"{watch_dir}\"")


def list_available_endpoints() -> None:
    """사용 가능한 API 엔드포인트 목록"""
    import requests
    
    try:
        resp = requests.get(f"{DEFAULT_API_BASE}/openapi.json")
        openapi = resp.json()
        paths = openapi.get("paths", {})
        
        print("\n" + "=" * 60)
        print("Available API Endpoints")
        print("=" * 60)
        
        for path, methods in sorted(paths.items()):
            for method in methods:
                if method.upper() in ['GET', 'POST', 'PUT', 'DELETE']:
                    print(f"  {method.upper():6} {path}")
        
        print(f"\nTotal: {len(paths)} endpoints")
        
    except Exception as e:
        print(f"Error fetching endpoints: {e}")
        print("Make sure the API server is running on localhost:8000")


def main():
    parser = argparse.ArgumentParser(
        description="GPTs File Bridge Worker - 파일 기반 API 호출 시스템",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Worker 시작 (기본 폴더)
  python file_bridge_worker.py --watch ./commands
  
  # OneDrive 폴더 사용
  python file_bridge_worker.py --watch "C:/Users/YourName/OneDrive/GPTs_Commands"
  
  # 샘플 명령 파일 생성
  python file_bridge_worker.py --create-samples ./commands
  
  # 사용 가능한 API 목록 보기
  python file_bridge_worker.py --list-endpoints
        """
    )
    
    parser.add_argument(
        "--watch", "-w",
        type=str,
        help="Watch directory for command files"
    )
    
    parser.add_argument(
        "--api-base", "-a",
        type=str,
        default=DEFAULT_API_BASE,
        help=f"API base URL (default: {DEFAULT_API_BASE})"
    )
    
    parser.add_argument(
        "--create-samples", "-c",
        type=str,
        metavar="DIR",
        help="Create sample command files in specified directory"
    )
    
    parser.add_argument(
        "--list-endpoints", "-l",
        action="store_true",
        help="List available API endpoints"
    )
    
    args = parser.parse_args()
    
    if args.list_endpoints:
        list_available_endpoints()
        return
    
    if args.create_samples:
        create_sample_command(args.create_samples)
        return
    
    if args.watch:
        worker = FileBridgeWorker(args.watch, args.api_base)
        asyncio.run(worker.run())
    else:
        parser.print_help()
        print("\n" + "=" * 50)
        print("Quick Start:")
        print("=" * 50)
        print("1. Create samples:  python file_bridge_worker.py --create-samples ./commands")
        print("2. Start worker:    python file_bridge_worker.py --watch ./commands")
        print("3. Check results:   dir ./commands/results")


if __name__ == "__main__":
    main()
