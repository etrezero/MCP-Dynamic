# GPTs File Bridge - 파일 기반 명령 전달 시스템

## 개요
GPTs가 HTTPS 없이 로컬 API를 호출할 수 있게 하는 파일 기반 브릿지 시스템입니다.

## 동작 방식

```
┌─────────────────┐     ┌──────────────────┐     ┌─────────────────┐
│                 │     │   OneDrive/      │     │                 │
│     GPTs        │────▶│   Google Drive   │────▶│  File Bridge    │
│  (클라우드)     │     │   (동기화 폴더)   │     │  Worker (로컬)  │
│                 │◀────│                  │◀────│                 │
└─────────────────┘     └──────────────────┘     └────────┬────────┘
                                                          │
                                                          ▼
                                                 ┌─────────────────┐
                                                 │   FastAPI       │
                                                 │   (localhost    │
                                                 │    :8000)       │
                                                 └─────────────────┘
```

## 폴더 구조

```
commands/                    # 동기화 폴더 (OneDrive/Google Drive)
├── command_xxx.json         # GPTs가 생성하는 명령 파일
├── processed/               # 처리 완료된 명령 파일
├── results/                 # 결과 파일 (GPTs가 읽음)
│   └── result_xxx.json
└── worker_status.json       # Worker 상태
```

## 사용법

### 1. Worker 시작

```bash
cd D:\Covenant\Docker_app\MCP_Dynamic\mcp\gpts_file_bridge

# 기본 폴더로 시작
python file_bridge_worker.py --watch ./commands

# OneDrive 폴더 사용 (동기화됨)
python file_bridge_worker.py --watch "C:\Users\YourName\OneDrive\GPTs_Commands"

# Google Drive 폴더 사용
python file_bridge_worker.py --watch "G:\My Drive\GPTs_Commands"
```

### 2. 샘플 명령 파일 생성

```bash
python file_bridge_worker.py --create-samples ./commands
```

### 3. 사용 가능한 API 확인

```bash
python file_bridge_worker.py --list-endpoints
```

## 명령 파일 형식

### command_*.json

```json
{
    "id": "unique_command_id",
    "endpoint": "/api/v1/fred-macro/indicators/key",
    "method": "GET",
    "params": {
        "param1": "value1"
    },
    "body": {}
}
```

### 지원 메서드
- GET: 데이터 조회
- POST: 데이터 생성/처리
- PUT: 데이터 수정
- DELETE: 데이터 삭제

## 결과 파일 형식

### result_*.json

```json
{
    "id": "unique_command_id",
    "command": {
        "endpoint": "/api/v1/fred-macro/indicators/key",
        "method": "GET"
    },
    "success": true,
    "status_code": 200,
    "data": {
        // API 응답 데이터
    },
    "duration": 0.234,
    "error": null,
    "executed_at": "2026-03-27T10:30:45.123456"
}
```

## GPTs 설정 가이드

### Custom Instructions에 추가할 내용

```
파일 기반 API 호출 시스템을 사용합니다.

명령 실행 방법:
1. 아래 형식의 JSON 파일을 생성합니다:
   {
     "id": "고유ID",
     "endpoint": "/api/경로",
     "method": "GET",
     "params": {}
   }

2. 파일명: command_[id].json
3. OneDrive/Google Drive의 GPTs_Commands 폴더에 저장
4. 결과: results/result_[id].json에서 확인

사용 가능한 API:
- GET /api/v1/fred-macro/indicators/key: 주요 거시경제 지표
- GET /api/v1/fred-macro/gdp: GDP 데이터
- GET /api/v1/fred-macro/inflation: 인플레이션 데이터
- GET /mcp/tools: MCP 도구 목록
- POST /mcp/run: MCP 도구 실행
- GET /api/v1/tdf-focus/funds: TDF 펀드 정보
- ... (전체 목록은 --list-endpoints로 확인)
```

## 주요 API 엔드포인트 예시

### 거시경제 데이터
```json
{"id": "macro_001", "endpoint": "/api/v1/fred-macro/indicators/key", "method": "GET"}
{"id": "macro_002", "endpoint": "/api/v1/fred-macro/gdp", "method": "GET", "params": {"years": 5}}
{"id": "macro_003", "endpoint": "/api/v1/fred-macro/inflation", "method": "GET"}
```

### TDF 펀드 분석
```json
{"id": "tdf_001", "endpoint": "/api/v1/tdf-focus/funds", "method": "GET"}
{"id": "tdf_002", "endpoint": "/api/v1/tdf-focus/performance", "method": "GET"}
{"id": "tdf_003", "endpoint": "/api/v1/tdf-peer/summary", "method": "GET"}
```

### 포트폴리오 백테스트
```json
{
    "id": "bt_001",
    "endpoint": "/api/v1/portfolio-backtest/backtest",
    "method": "POST",
    "body": {
        "portfolio": {"SPY": 60, "AGG": 40},
        "start_date": "2020-01-01",
        "end_date": "2025-12-31"
    }
}
```

### MCP 도구 실행
```json
{
    "id": "mcp_001",
    "endpoint": "/mcp/run",
    "method": "POST",
    "body": {
        "tool": "hello_world",
        "params": {"name": "GPTs"}
    }
}
```

## 트러블슈팅

### Worker가 시작되지 않음
```bash
# aiohttp 설치 확인
pip install aiohttp

# 서버 연결 확인
curl http://localhost:8000/health
```

### 결과 파일이 생성되지 않음
1. `worker_status.json`에서 Worker 상태 확인
2. `file_bridge.log`에서 에러 확인
3. 명령 파일 JSON 형식 검증

### OneDrive 동기화 지연
- 수동 동기화 실행
- 파일 크기가 작으므로 보통 1-2초 내 동기화
