# MCP 서버 개발 가이드 (공식 문서 요약)

> 출처: https://modelcontextprotocol.io/docs/develop/build-server
> 
> 작성일: 2026-02-05

---

## 🎯 핵심 요약

### MCP 서버가 제공하는 3가지 기능

1. **Resources**: 파일 같은 데이터 (API 응답, 파일 내용 등)
2. **Tools**: LLM이 호출할 수 있는 함수 (사용자 승인 필요)
3. **Prompts**: 특정 작업을 위한 사전 작성된 템플릿

---

## ⚠️ 중요: STDIO 서버의 로깅 규칙

### 절대 하지 말아야 할 것

```python
# ❌ 잘못된 방법 (STDIO 서버)
print("Processing request")  # stdout에 출력 - JSON-RPC 메시지 손상!
```

### 올바른 방법

```python
# ✅ 올바른 방법 (STDIO 서버)
import logging
logging.info("Processing request")  # stderr로 출력
```

**이유**: STDIO 기반 서버에서 stdout에 출력하면 JSON-RPC 메시지가 손상되어 서버가 작동하지 않습니다.

---

## 📋 시스템 요구사항

- **Python**: 3.10 이상
- **MCP SDK**: 1.2.0 이상
- **의존성**: `mcp[cli]`, `httpx` 등

---

## 🏗️ 기본 서버 구조

### 1. 패키지 임포트 및 초기화

```python
from typing import Any
import httpx
from mcp.server.fastmcp import FastMCP

# FastMCP 서버 초기화
mcp = FastMCP("server-name")
```

### 2. 도구 정의

```python
@mcp.tool()
async def my_tool(param: str) -> str:
    """도구 설명 (docstring이 자동으로 도구 정의에 사용됨)
    
    Args:
        param: 매개변수 설명
    """
    # 도구 로직
    return "결과"
```

### 3. 서버 실행

```python
def main():
    mcp.run(transport="stdio")

if __name__ == "__main__":
    main()
```

---

## 🔧 Claude Desktop 설정

### 설정 파일 위치

- **Windows**: `%APPDATA%\Claude\claude_desktop_config.json`
- **macOS**: `~/Library/Application Support/Claude/claude_desktop_config.json`
- **Linux**: 미지원 (직접 클라이언트 구축 필요)

### 설정 예제

#### Python 스크립트 (uv 사용)

```json
{
  "mcpServers": {
    "server-name": {
      "command": "uv",
      "args": [
        "--directory",
        "/ABSOLUTE/PATH/TO/SERVER/FOLDER",
        "run",
        "server.py"
      ]
    }
  }
}
```

#### Python 스크립트 (직접 실행)

```json
{
  "mcpServers": {
    "server-name": {
      "command": "python",
      "args": [
        "/ABSOLUTE/PATH/TO/server.py"
      ]
    }
  }
}
```

#### 환경 변수 포함

```json
{
  "mcpServers": {
    "server-name": {
      "command": "python",
      "args": ["/path/to/server.py"],
      "env": {
        "API_KEY": "your-key",
        "DB_HOST": "localhost"
      }
    }
  }
}
```

---

## 🐛 일반적인 문제 및 해결책

### 1. 서버가 Claude Desktop에 표시되지 않음

**원인**:
- JSON 문법 오류
- 절대 경로가 아님
- 파일 경로 오류
- Claude Desktop 재시작 안 함

**해결**:
```bash
# JSON 유효성 검사
python -c "import json; json.load(open('config.json'))"

# 절대 경로 확인 (Windows)
cd  # 현재 절대 경로 출력

# 절대 경로 확인 (macOS/Linux)
pwd

# Claude Desktop 완전히 재시작
```

### 2. stdout 출력으로 인한 서버 손상

**증상**: 서버가 시작되지만 도구가 작동하지 않음

**원인**: `print()` 사용

**해결**:
```python
import logging

# 로깅 설정
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('server.log'),  # 파일로 저장
        logging.StreamHandler()  # stderr로 출력
    ]
)

logger = logging.getLogger(__name__)

# 사용
logger.info("Processing request")
logger.error("Error occurred")
```

### 3. 경로 문제 (Windows)

**잘못된 예**:
```json
"args": ["C:\path\to\server.py"]  # ❌ 백슬래시 하나
```

**올바른 예**:
```json
"args": ["C:\\path\\to\\server.py"]  # ✅ 이중 백슬래시
또는
"args": ["C:/path/to/server.py"]     # ✅ 슬래시
```

---

## 📊 MCP 서버 작동 흐름

1. **사용자 질문** → Claude Desktop
2. **Claude 분석** → 사용할 도구 결정
3. **도구 실행** → MCP 서버를 통해 실행
4. **결과 반환** → Claude에게 전달
5. **자연어 응답** → 사용자에게 표시

---

## ✅ 베스트 프랙티스

### 1. 로깅
- ✅ `logging` 라이브러리 사용
- ✅ stderr 또는 파일로 출력
- ❌ `print()` 사용 금지 (STDIO 서버)

### 2. 타입 힌트
```python
@mcp.tool()
async def my_tool(param: str) -> str:  # 타입 명시
    """명확한 docstring 작성"""
    pass
```

### 3. 에러 처리
```python
@mcp.tool()
async def my_tool(param: str) -> str:
    try:
        # 로직
        return "success"
    except Exception as e:
        logger.error(f"Error: {e}")
        return f"Error occurred: {str(e)}"
```

### 4. 비동기 작업
```python
# HTTP 요청 등은 async/await 사용
async def fetch_data(url: str) -> dict:
    async with httpx.AsyncClient() as client:
        response = await client.get(url)
        return response.json()
```

---

## 🔍 디버깅 팁

### 서버 수동 실행
```bash
# 서버를 직접 실행해서 오류 확인
python server.py
```

### 로그 파일 확인
```python
# 서버에 로그 파일 추가
logging.basicConfig(
    filename='mcp_server.log',
    level=logging.DEBUG
)
```

### Claude Desktop 개발자 도구
1. Claude Desktop에서 `Ctrl+Shift+I` (Windows) 또는 `Cmd+Option+I` (macOS)
2. Console 탭에서 오류 확인

---

## 📦 예제: 간단한 MCP 서버

```python
from mcp.server.fastmcp import FastMCP
import logging

# 로깅 설정 (중요!)
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('server.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# 서버 초기화
mcp = FastMCP("my-server")

@mcp.tool()
async def greet(name: str) -> str:
    """사용자에게 인사합니다
    
    Args:
        name: 인사할 사람의 이름
    """
    logger.info(f"Greeting {name}")
    return f"Hello, {name}!"

def main():
    logger.info("Starting MCP server")
    mcp.run(transport="stdio")

if __name__ == "__main__":
    main()
```

### Claude Desktop 설정

```json
{
  "mcpServers": {
    "my-server": {
      "command": "python",
      "args": ["C:\\path\\to\\server.py"]
    }
  }
}
```

---

## 🎓 추가 학습 자료

- [Building a client](https://modelcontextprotocol.io/docs/develop/build-client)
- [Example servers](https://modelcontextprotocol.io/examples)
- [Debugging Guide](https://modelcontextprotocol.io/legacy/tools/debugging)
- [Building MCP with LLMs](https://modelcontextprotocol.io/tutorials/building-mcp-with-llms)

---

## 🚨 체크리스트

MCP 서버 배포 전 확인사항:

- [ ] `print()` 대신 `logging` 사용
- [ ] 모든 경로가 절대 경로
- [ ] JSON 설정 파일 문법 검증
- [ ] 타입 힌트와 docstring 작성
- [ ] 에러 처리 구현
- [ ] 수동 실행으로 테스트
- [ ] 로그 파일 생성 확인
- [ ] Claude Desktop 완전히 재시작

---

**마지막 업데이트**: 2026-02-05
