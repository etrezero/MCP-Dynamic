# Claude Desktop 설정 가이드 - 기존 서버 보존

## ⚠️ 중요: 기존 서버 설정 보존

이 가이드는 **기존 MCP 서버 설정을 유지**하면서 `dynamic-tools` 서버만 추가하는 방법입니다.

---

## 방법 1: 수동 편집 (권장)

### 1단계: 설정 파일 백업

```powershell
Copy-Item "$env:APPDATA\Claude\claude_desktop_config.json" "$env:APPDATA\Claude\claude_desktop_config.backup.json"
```

### 2단계: 설정 파일 열기

```powershell
notepad "$env:APPDATA\Claude\claude_desktop_config.json"
```

### 3단계: dynamic-tools 서버 추가

**기존 설정이 이런 형태라면:**

```json
{
  "mcpServers": {
    "existing-server-1": {
      "command": "node",
      "args": ["path/to/server1.js"]
    },
    "existing-server-2": {
      "command": "python",
      "args": ["path/to/server2.py"]
    }
  }
}
```

**다음과 같이 추가하세요:**

```json
{
  "mcpServers": {
    "existing-server-1": {
      "command": "node",
      "args": ["path/to/server1.js"]
    },
    "existing-server-2": {
      "command": "python",
      "args": ["path/to/server2.py"]
    },
    "dynamic-tools": {
      "command": "python",
      "args": [
        "d:\\Covenant\\Docker_app\\MCP_Dynamic\\mcp-dynamic-server\\server.py"
      ]
    }
  }
}
```

**주의사항:**
- 각 서버 항목 사이에 쉼표(`,`)를 잊지 마세요
- 마지막 항목 뒤에는 쉼표를 붙이지 마세요
- 경로의 백슬래시는 두 번(`\\`) 입력하세요

### 4단계: 저장하고 Claude Desktop 재시작

---

## 방법 2: PowerShell로 안전하게 추가

```powershell
# 1. 백업
$configFile = "$env:APPDATA\Claude\claude_desktop_config.json"
Copy-Item $configFile "$configFile.backup"

# 2. 기존 설정 읽기
$config = Get-Content $configFile -Raw | ConvertFrom-Json

# 3. dynamic-tools 추가 (기존 서버는 그대로 유지)
$config.mcpServers | Add-Member -MemberType NoteProperty -Name "dynamic-tools" -Value @{
    command = "python"
    args = @("d:\\Covenant\\Docker_app\\MCP_Dynamic\\mcp-dynamic-server\\server.py")
} -Force

# 4. 저장
$config | ConvertTo-Json -Depth 10 | Set-Content $configFile -Encoding UTF8

# 5. 확인
Write-Host "Registered MCP Servers:"
$config.mcpServers.PSObject.Properties.Name
```

---

## 방법 3: 기존 서버 확인 후 추가

### 현재 등록된 서버 확인

```powershell
$config = Get-Content "$env:APPDATA\Claude\claude_desktop_config.json" -Raw | ConvertFrom-Json
Write-Host "Current MCP Servers:"
$config.mcpServers.PSObject.Properties | ForEach-Object {
    Write-Host "  - $($_.Name)"
}
```

### dynamic-tools가 이미 있는지 확인

```powershell
$config = Get-Content "$env:APPDATA\Claude\claude_desktop_config.json" -Raw | ConvertFrom-Json
if ($config.mcpServers.'dynamic-tools') {
    Write-Host "dynamic-tools already exists"
} else {
    Write-Host "dynamic-tools not found - safe to add"
}
```

---

## 백업에서 복원

만약 설정을 잘못 수정했다면:

```powershell
Copy-Item "$env:APPDATA\Claude\claude_desktop_config.backup.json" "$env:APPDATA\Claude\claude_desktop_config.json"
```

---

## 설정 파일 예제

### 예제 1: 다른 MCP 서버들과 함께

```json
{
  "mcpServers": {
    "filesystem": {
      "command": "npx",
      "args": ["-y", "@modelcontextprotocol/server-filesystem", "/path/to/allowed/files"]
    },
    "git": {
      "command": "uvx",
      "args": ["mcp-server-git", "--repository", "/path/to/git/repo"]
    },
    "dynamic-tools": {
      "command": "python",
      "args": [
        "d:\\Covenant\\Docker_app\\MCP_Dynamic\\mcp-dynamic-server\\server.py"
      ]
    }
  }
}
```

### 예제 2: dynamic-tools만 있을 때

```json
{
  "mcpServers": {
    "dynamic-tools": {
      "command": "python",
      "args": [
        "d:\\Covenant\\Docker_app\\MCP_Dynamic\\mcp-dynamic-server\\server.py"
      ]
    }
  }
}
```

---

## ✅ 검증

Claude Desktop 재시작 후:

1. Claude에게 물어보세요: "사용 가능한 도구가 뭐야?"
2. 기존 서버의 도구들 + dynamic-tools의 도구들이 모두 보여야 합니다:
   - 기존 서버의 도구들 (예: filesystem, git 등)
   - hello_world
   - text_analyzer
   - system_info

---

## 🔍 트러블슈팅

### 기존 서버가 안 보일 때

설정 파일을 확인하세요:
```powershell
Get-Content "$env:APPDATA\Claude\claude_desktop_config.json"
```

JSON 형식이 올바른지 확인:
- 중괄호 `{}` 짝이 맞는지
- 쉼표 `,` 위치가 올바른지
- 따옴표 `"` 짝이 맞는지

### 백업에서 복원

```powershell
Copy-Item "$env:APPDATA\Claude\claude_desktop_config.backup.json" "$env:APPDATA\Claude\claude_desktop_config.json"
```

---

## 📝 참고

- **설정 파일 위치**: `%APPDATA%\Claude\claude_desktop_config.json`
- **백업 파일 위치**: `%APPDATA%\Claude\claude_desktop_config.backup.json`
- **서버 로그**: `mcp-dynamic-server.log` (서버 실행 디렉토리)
