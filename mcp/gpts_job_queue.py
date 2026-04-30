# -*- coding: utf-8 -*-
"""
GPTs Job Queue System
=====================
GPTs가 로컬 MCP 서버에 직접 접근할 수 없는 환경에서
Job Queue 방식으로 비동기 통신을 구현합니다.

Architecture:
1. GPTs → 외부 서버에 Job 생성 (GitHub Gist, Pastebin, Firebase 등)
2. 로컬 서버 → 주기적으로 Job 폴링
3. 로컬 서버 → Job 실행 후 결과 업로드
4. GPTs → 결과 조회

이 파일은 로컬에서 실행되는 Job Worker입니다.
"""

import json
import time
import asyncio
import logging
import requests
from pathlib import Path
from datetime import datetime
from typing import Optional, Dict, Any

# 로깅 설정
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s'
)
logger = logging.getLogger("gpts_job_worker")

# MCP 브릿지 임포트
import sys
sys.path.insert(0, str(Path(__file__).parent))
from mcp_http_bridge import get_registry


class JobQueueWorker:
    """
    Job Queue Worker - 외부 서버에서 Job을 폴링하고 실행
    
    지원하는 외부 저장소:
    1. GitHub Gist (무료, 안정적)
    2. JSONBin.io (무료 API)
    3. 로컬 파일 (테스트용)
    """
    
    def __init__(self, storage_type: str = "local", config: Dict = None):
        self.storage_type = storage_type
        self.config = config or {}
        self.registry = get_registry()
        self.job_dir = Path(__file__).parent.parent / "jobs"
        self.job_dir.mkdir(exist_ok=True)
        
    async def poll_jobs(self) -> list:
        """대기 중인 Job 목록 조회"""
        if self.storage_type == "local":
            return self._poll_local_jobs()
        elif self.storage_type == "gist":
            return await self._poll_gist_jobs()
        elif self.storage_type == "jsonbin":
            return await self._poll_jsonbin_jobs()
        return []
    
    def _poll_local_jobs(self) -> list:
        """로컬 파일 기반 Job 폴링"""
        pending_dir = self.job_dir / "pending"
        pending_dir.mkdir(exist_ok=True)
        
        jobs = []
        for job_file in pending_dir.glob("*.json"):
            try:
                with open(job_file, 'r', encoding='utf-8') as f:
                    job = json.load(f)
                    job['_file'] = str(job_file)
                    jobs.append(job)
            except Exception as e:
                logger.error(f"Job 파일 읽기 실패: {job_file} - {e}")
        
        return jobs
    
    async def execute_job(self, job: Dict) -> Dict:
        """Job 실행"""
        job_id = job.get('id', 'unknown')
        tool_name = job.get('tool')
        params = job.get('params', {})
        
        logger.info(f"🚀 Job 실행: {job_id} - {tool_name}")
        
        start_time = time.time()
        
        try:
            result = await self.registry.execute_tool(tool_name, params)
            duration = time.time() - start_time
            
            return {
                'job_id': job_id,
                'status': 'completed',
                'success': True,
                'result': result,
                'error': None,
                'duration': duration,
                'completed_at': datetime.now().isoformat()
            }
            
        except Exception as e:
            duration = time.time() - start_time
            logger.error(f"❌ Job 실행 실패: {job_id} - {e}")
            
            return {
                'job_id': job_id,
                'status': 'failed',
                'success': False,
                'result': None,
                'error': str(e),
                'duration': duration,
                'completed_at': datetime.now().isoformat()
            }
    
    def save_result(self, job: Dict, result: Dict):
        """결과 저장"""
        if self.storage_type == "local":
            self._save_local_result(job, result)
    
    def _save_local_result(self, job: Dict, result: Dict):
        """로컬 파일에 결과 저장"""
        # pending → completed 이동
        completed_dir = self.job_dir / "completed"
        completed_dir.mkdir(exist_ok=True)
        
        job_id = job.get('id', 'unknown')
        result_file = completed_dir / f"{job_id}.json"
        
        with open(result_file, 'w', encoding='utf-8') as f:
            json.dump(result, f, ensure_ascii=False, indent=2, default=str)
        
        # pending 파일 삭제
        if '_file' in job:
            try:
                Path(job['_file']).unlink()
            except:
                pass
        
        logger.info(f"✅ 결과 저장: {result_file}")
    
    async def run_worker(self, poll_interval: int = 5):
        """Worker 메인 루프"""
        logger.info(f"🔄 Job Worker 시작 (storage: {self.storage_type}, interval: {poll_interval}s)")
        
        while True:
            try:
                jobs = await self.poll_jobs()
                
                for job in jobs:
                    result = await self.execute_job(job)
                    self.save_result(job, result)
                
                if jobs:
                    logger.info(f"✅ {len(jobs)}개 Job 처리 완료")
                    
            except Exception as e:
                logger.error(f"Worker 오류: {e}")
            
            await asyncio.sleep(poll_interval)


def create_test_job(tool: str, params: Dict = None) -> str:
    """테스트용 Job 생성"""
    job_dir = Path(__file__).parent.parent / "jobs" / "pending"
    job_dir.mkdir(parents=True, exist_ok=True)
    
    job_id = f"job_{int(time.time() * 1000)}"
    job = {
        'id': job_id,
        'tool': tool,
        'params': params or {},
        'created_at': datetime.now().isoformat(),
        'status': 'pending'
    }
    
    job_file = job_dir / f"{job_id}.json"
    with open(job_file, 'w', encoding='utf-8') as f:
        json.dump(job, f, ensure_ascii=False, indent=2)
    
    print(f"✅ Job 생성: {job_file}")
    return job_id


def get_job_result(job_id: str) -> Optional[Dict]:
    """Job 결과 조회"""
    result_file = Path(__file__).parent.parent / "jobs" / "completed" / f"{job_id}.json"
    
    if result_file.exists():
        with open(result_file, 'r', encoding='utf-8') as f:
            return json.load(f)
    return None


# CLI
if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="GPTs Job Queue Worker")
    parser.add_argument("--mode", choices=["worker", "create", "result"], default="worker")
    parser.add_argument("--tool", help="도구 이름 (create 모드)")
    parser.add_argument("--params", help="파라미터 JSON (create 모드)")
    parser.add_argument("--job-id", help="Job ID (result 모드)")
    parser.add_argument("--interval", type=int, default=5, help="폴링 간격 (초)")
    
    args = parser.parse_args()
    
    if args.mode == "worker":
        worker = JobQueueWorker(storage_type="local")
        asyncio.run(worker.run_worker(poll_interval=args.interval))
        
    elif args.mode == "create":
        if not args.tool:
            print("❌ --tool 필수")
        else:
            params = json.loads(args.params) if args.params else {}
            job_id = create_test_job(args.tool, params)
            print(f"Job ID: {job_id}")
            
    elif args.mode == "result":
        if not args.job_id:
            print("❌ --job-id 필수")
        else:
            result = get_job_result(args.job_id)
            if result:
                print(json.dumps(result, ensure_ascii=False, indent=2))
            else:
                print("❌ 결과 없음 (아직 처리 중이거나 존재하지 않음)")
