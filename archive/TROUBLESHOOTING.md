# Claude Desktop 설정 트러블슈팅 가이드

## 현재 상황
JSON 토큰 오류가 발생하고 있습니다.

## 테스트 순서

### 1단계: 최소 설정으로 테스트 (현재 적용됨)
```json
{
  "mcpServers": {
    "dynamic-tools": {
      "command": "python",
      "args": [
        "c:\\Covenant\\Docker_app\\MCP_Dynamic\\mcp-dynamic-server\\server.py"
      ]
    }
  }
}
```

**테스트 방법:**
1. Claude Desktop 종료
2. 위 설정 적용 완료
3. Claude Desktop 실행
4. 개발자 도구(Ctrl+Shift+I) 열기
5. Console 탭에서 오류 확인

### 2단계: 전체 설정 (문제없으면 적용)
```json
{
  "mcpServers": {
    "local-data-stdio": {
      "command": "C:\\Covenant\\Docker_app\\.venv_integrated\\Scripts\\python.exe",
      "args": ["C:\\Covenant\\Docker_app\\MCP_GPT\\main_stdio.py"],
      "env": {
        "DB_HOST": "192.168.195.55",
        "DB_PORT": "3306",
        "DB_USER": "solution",
        "DB_PASSWORD": "Solution123!",
        "DB_NAME": "dt"
      }
    },
    "dynamic-tools": {
      "command": "python",
      "args": [
        "c:\\Covenant\\Docker_app\\MCP_Dynamic\\mcp-dynamic-server\\server.py"
      ]
    }
  }
}
```

## 가능한 문제들

### 1. Python 경로 문제
```powershell
# Python이 PATH에 있는지 확인
python --version

# 또는 절대 경로 사용
where.exe python
```

### 2. 서버 파일 존재 확인
```powershell
Test-Path "c:\Covenant\Docker_app\MCP_Dynamic\mcp-dynamic-server\server.py"
Test-Path "C:\Covenant\Docker_app\MCP_GPT\main_stdio.py"
```

### 3. 수동 서버 테스트
```powershell
# dynamic-tools 서버 테스트
cd c:\Covenant\Docker_app\MCP_Dynamic\mcp-dynamic-server
python server.py

# local-data-stdio 서버 테스트
cd C:\Covenant\Docker_app\MCP_GPT
C:\Covenant\Docker_app\.venv_integrated\Scripts\python.exe main_stdio.py
```

### 4. 설정 파일 초기화 (최후의 수단)
```powershell
# 기존 설정 백업
Copy-Item "$env:APPDATA\Claude\claude_desktop_config.json" "$env:APPDATA\Claude\claude_desktop_config.backup2.json"

# 완전 초기화
Remove-Item "$env:APPDATA\Claude\claude_desktop_config.json"

# Claude Desktop 재시작 후 새로 설정
```

## 오류별 해결책

### "Invalid token" 오류
- JSON 문법 오류
- 파일 인코딩 문제 (UTF-8 BOM)
- 숨겨진 특수문자

### "Command not found" 오류
- Python 경로가 잘못됨
- PATH 설정 문제

### "Module not found" 오류
- Python 패키지 미설치
- 가상환경 활성화 안됨

## PowerShell 명령어 모음

### 현재 설정 확인
```powershell
Get-Content "$env:APPDATA\Claude\claude_desktop_config.json" -Raw
```

### JSON 유효성 검사
```powershell
Get-Content "$env:APPDATA\Claude\claude_desktop_config.json" -Raw | ConvertFrom-Json
```

### 최소 설정으로 되돌리기
```powershell
[System.IO.File]::WriteAllText("$env:APPDATA\Claude\claude_desktop_config.json", @'
{
  "mcpServers": {
    "dynamic-tools": {
      "command": "python",
      "args": ["c:\\Covenant\\Docker_app\\MCP_Dynamic\\mcp-dynamic-server\\server.py"]
    }
  }
}
'@, [System.Text.UTF8Encoding]::new($false))
```

### 전체 설정으로 업그레이드
```powershell
[System.IO.File]::WriteAllText("$env:APPDATA\Claude\claude_desktop_config.json", @'
{
  "mcpServers": {
    "local-data-stdio": {
      "command": "C:\\Covenant\\Docker_app\\.venv_integrated\\Scripts\\python.exe",
      "args": ["C:\\Covenant\\Docker_app\\MCP_GPT\\main_stdio.py"],
      "env": {
        "DB_HOST": "192.168.195.55",
        "DB_PORT": "3306",
        "DB_USER": "solution",
        "DB_PASSWORD": "Solution123!",
        "DB_NAME": "dt"
      }
    },
    "dynamic-tools": {
      "command": "python",
      "args": ["c:\\Covenant\\Docker_app\\MCP_Dynamic\\mcp-dynamic-server\\server.py"]
    }
  }
}
'@, [System.Text.UTF8Encoding]::new($false))
```
