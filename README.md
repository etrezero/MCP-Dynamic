# Dynamic MCP Tool Registry Server

🚀 **Hot Reload를 지원하는 동적 MCP 도구 레지스트리 서버**

YAML 정의 파일과 JSX React Vite의 `components.json`을 자동으로 스캔하여
**137개+ 도구**를 Claude Desktop / Cursor / VS Code의 MCP 도구로 즉시 노출합니다.

> 📍 **현재 환경**: `D:\Covenant\Docker_app\MCP_Dynamic\` (2026-04 D 드라이브 마이그레이션 완료)

---

## ✨ 주요 기능

| 기능 | 설명 |
|---|---|
| 🔄 **Hot Reload** | `tools/*.tool.yaml` 추가/수정/삭제 시 자동 리로드 + `tools/list_changed` 알림 |
| 🌐 **HTTP 프록시 자동 등록** | `JSX React Vite/components.json`의 `hasAPI=true` 컴포넌트 → MCP 도구 자동 변환 |
| 🐍 **멀티 런타임** | `python` · `javascript` · `shell` · `http_proxy` 4종 실행기 지원 |
| 📁 **파일 드롭 = 등록** | YAML 한 장 + 스크립트 한 장으로 도구 추가 |
| 🛡️ **STDIO 안전** | 모든 로그는 `stderr` + 파일로만 (stdout 오염 없음) |

---

## �� 현재 등록된 도구 통계 (2026-04-30 기준)

```
✅ YAML 도구 15개      ─ tools/*.tool.yaml
✅ API 자동 등록 122개 ─ components.json (40 컴포넌트)
─────────────────────────────────
   합계 약 137개 도구
```

### YAML 도구 목록 (15개)
`fund_chart_generator`, `fund_comment_generator`, `fund_performance_analyzer`,
`fund_report_generator`, `hello_world`, `help`, `jsx_dashboard`,
`mysql_chart`, `mysql_dashboard`, `mysql_export`, `mysql_pivot`, `mysql_query`,
`tdf_market_analyzer`, `text_analyzer`, `welcome`

### HTTP 프록시 도구 (자동 생성)
`api_fred_macro_*`, `api_tdf_bt_*`, `api_eff_frontier_*`,
`api_fund_06k04_*`, `api_regime_*`, `api_fx_*`, `api_kpi_*` 등 122개
→ JSX FastAPI(`localhost:8000`) 엔드포인트를 그대로 호출

---

## 📦 설치 및 환경

### 1) 가상환경 + 의존성

```powershell
cd D:\Covenant\Docker_app\MCP_Dynamic
& "C:\Program Files\Python312\python.exe" -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt requests
```

`requirements.txt`:
```
mcp>=1.0.0
pyyaml>=6.0
watchdog>=3.0.0
psutil>=5.9.0
```

### 2) Claude Desktop 등록

`%APPDATA%\Claude\claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "dynamic-tools-hotreload": {
      "command": "D:\\Covenant\\Docker_app\\MCP_Dynamic\\.venv\\Scripts\\python.exe",
      "args": [
        "D:\\Covenant\\Docker_app\\MCP_Dynamic\\mcp-dynamic-server\\server_hotreload.py"
      ],
      "cwd": "D:\\Covenant\\Docker_app\\MCP_Dynamic\\mcp-dynamic-server"
    }
  }
}
```

> Claude Desktop **종료** 상태에서 저장 후 재실행하세요. 🔨 아이콘에서 137개 도구 확인.

### 3) (선택) HTTP 프록시 도구 사용 시 — JSX FastAPI 실행

```powershell
cd "D:\Covenant\Docker_app\JSX React Vite"
.\.venv\Scripts\python.exe -m uvicorn jsx_dashboard:app --host 0.0.0.0 --port 8000
# 또는
.\통합_서버_실행.bat
```

---

## 🚀 빠른 시작

Claude Desktop에서 다음을 호출:
- `welcome` — 환영 메시지 + 빠른 가이드
- `help` — 상세 사용법, 등록 방법, 예시

---

## 📝 새 도구 추가하는 법

`tools/` 폴더에 두 파일만 추가하면 끝 (재시작 불필요).

### 예 1) Python 도구

`tools/my_tool.tool.yaml`
```yaml
name: my_tool
version: "1.0.0"
description: "내 첫 도구"
tags: [example]

executor:
  type: python
  entry: ./my_tool.py
  function: main

input_schema:
  type: object
  properties:
    text:
      type: string
      description: "입력 텍스트"
  required: [text]
```

`tools/my_tool.py`
```python
def main(text: str) -> str:
    return f"받은 입력: {text}"
```

저장 즉시 로그에 `[NEW] → [OK] 도구 등록 완료: my_tool` 표시되고,
Claude 세션에 `tools/list_changed` 알림이 자동 발송됩니다.

### 예 2) HTTP 프록시 도구 (수동 정의)

```yaml
name: my_api_call
description: "특정 API 호출"
executor:
  type: http_proxy
  url: http://localhost:8000/api/v1/my-endpoint
  method: GET
input_schema:
  type: object
  properties:
    method: { type: string, enum: [GET, POST], default: GET }
    params: { type: string, default: "", description: "쿼리 파라미터(JSON)" }
```

### 예 3) Shell 도구

```yaml
name: disk_check
description: "디스크 사용량"
executor:
  type: shell
  command: "powershell -Command \"Get-PSDrive {drive}\""
input_schema:
  type: object
  properties:
    drive: { type: string, default: "D" }
```

---

## 🌐 components.json 자동 등록

`D:\Covenant\Docker_app\JSX React Vite\components.json`의 `hasAPI=true` 항목을 자동 스캔하여 `api_*` 형태의 MCP 도구로 변환합니다.

예시:
```json
{
  "id": "FREDMacro",
  "title": "FRED Macro",
  "service": "fred_macro_service",
  "hasAPI": true,
  "apiEndpoints": ["/api/v1/fred-macro/gdp", "/api/v1/fred-macro/cpi"]
}
```

→ 자동 변환:
- `api_fred_macro_gdp` → HTTP GET `http://localhost:8000/api/v1/fred-macro/gdp`
- `api_fred_macro_cpi` → HTTP GET `http://localhost:8000/api/v1/fred-macro/cpi`

> 도구 이름은 64자 제한(`mcp__dynamic-tools-hotreload__` 접두사 포함)에 맞춰 자동 축약됩니다 (예: `portfolio_backtest` → `portfolio_bt`).

---

## 🛠️ 프로젝트 구조

```
MCP_Dynamic/
├── .venv/                                 # Python 가상환경
├── mcp/                                   # 레거시 wrapper
├── mcp-dynamic-server/                    # 메인 서버
│   ├── server_hotreload.py                # Hot Reload v2.0 (메인)
│   ├── tools/                             # 15개 도구 정의/스크립트
│   └── mcp-dynamic-server-hotreload.log   # 서버 로그
├── archive/                               # 레거시 버전 보관
├── config_backups/                        # Claude config 백업
├── requirements.txt
└── README.md
```

---

## 🔍 로그 확인

```powershell
# 실시간 모니터링
Get-Content "D:\Covenant\Docker_app\MCP_Dynamic\mcp-dynamic-server\mcp-dynamic-server-hotreload.log" -Wait

# 최근 30줄
Get-Content "D:\Covenant\Docker_app\MCP_Dynamic\mcp-dynamic-server\mcp-dynamic-server-hotreload.log" -Tail 30
```

### 정상 부팅 로그
```
[START] Dynamic MCP Tool Registry Server (Hot Reload v2.0) 시작
발견된 YAML 도구 파일: 15개
[OK] 도구 등록 완료: fund_chart_generator
... (15개)
[COMPONENTS] components.json에서 122개 API 도구 자동 등록 완료
[WATCH] 파일 감시 시작
[READY] STDIO 서버 연결됨
```

---

## 🐛 문제 해결

| 증상 | 점검 |
|---|---|
| 도구 목록에 안 나타남 | Claude Desktop **완전 종료** 후 재시작 / config JSON 유효성 / `.venv\Scripts\python.exe` 실재 여부 |
| `api_*` 122개가 없음 | `components.json` 경로 확인 (`D:\Covenant\Docker_app\JSX React Vite\components.json`) |
| `api_*` 호출 시 "연결 실패" | JSX FastAPI(`localhost:8000`) 미실행 → `통합_서버_실행.bat` |
| Hot Reload 무반응 | 로그에 `[WATCH]` 확인 / 파일명 `*.tool.yaml` 확인 |
| `[NOTIFY] 클라이언트 세션 없음` | 정상 (연결 전 시점) |

---

## 🔗 다른 MCP 서버와의 관계

| # | 이름 | 역할 |
|---|---|---|
| 1 | `covenant-standalone` | Covenant 메인 도구 |
| 2 | `mcp-news-summary` | 뉴스 수집/AI 요약 |
| 3 | `mcp-email-pdf-summary` | Outlook PDF 첨부 요약 |
| 4 | **`dynamic-tools-hotreload`** | **본 서버 — 137개 동적 도구** |

---

## 📝 변경 이력

- **2026-04-30** — D 드라이브 마이그레이션, Claude config 4번째 서버로 등록, README 재정비
- **2026-02-09** — `components.json` 자동 변환 (HTTP 프록시) 추가
- **v2.0** — Hot Reload + `tools/list_changed` 알림 지원
- **v1.0** — 초기 FastMCP 기반 구현 (`archive/server_legacy_fastmcp.py`)

---

## 📄 라이선스

MIT License

**Made with ❤️ for Claude Desktop MCP**