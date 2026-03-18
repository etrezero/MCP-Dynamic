# Claude Desktop 설정 스크립트
# 이 스크립트는 Claude Desktop 설정 파일에 MCP 서버를 자동으로 추가합니다

$configDir = "$env:APPDATA\Claude"
$configFile = "$configDir\claude_desktop_config.json"
$serverPath = "$PSScriptRoot\server.py"

Write-Host "=== Claude Desktop MCP 서버 설정 ===" -ForegroundColor Cyan
Write-Host ""

# 1. 설정 디렉토리 확인/생성
if (-not (Test-Path $configDir)) {
    Write-Host "설정 디렉토리 생성: $configDir" -ForegroundColor Yellow
    New-Item -ItemType Directory -Path $configDir -Force | Out-Null
}

# 2. Python 경로 찾기
$pythonPath = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $pythonPath) {
    Write-Host "❌ Python을 찾을 수 없습니다. Python을 설치해주세요." -ForegroundColor Red
    exit 1
}
Write-Host "✓ Python 경로: $pythonPath" -ForegroundColor Green

# 3. 서버 파일 확인
if (-not (Test-Path $serverPath)) {
    Write-Host "❌ 서버 파일을 찾을 수 없습니다: $serverPath" -ForegroundColor Red
    exit 1
}
Write-Host "✓ 서버 파일: $serverPath" -ForegroundColor Green

# 4. 설정 객체 생성
$serverPathEscaped = $serverPath -replace '\\', '\\'

$newServer = @{
    "dynamic-tools" = @{
        command = "python"
        args = @($serverPathEscaped)
    }
}

# 5. 기존 설정 파일 읽기 또는 새로 생성
if (Test-Path $configFile) {
    Write-Host "기존 설정 파일 발견" -ForegroundColor Yellow
    $config = Get-Content $configFile -Raw | ConvertFrom-Json
    
    # mcpServers가 없으면 추가
    if (-not $config.mcpServers) {
        $config | Add-Member -MemberType NoteProperty -Name "mcpServers" -Value @{} -Force
    }
    
    # dynamic-tools 서버 추가/업데이트
    $mcpServers = $config.mcpServers | ConvertTo-Json -Depth 10 | ConvertFrom-Json
    $mcpServers | Add-Member -MemberType NoteProperty -Name "dynamic-tools" -Value $newServer."dynamic-tools" -Force
    $config.mcpServers = $mcpServers
} else {
    Write-Host "새 설정 파일 생성" -ForegroundColor Yellow
    $config = @{
        mcpServers = $newServer
    }
}

# 6. 설정 파일 저장
$configJson = $config | ConvertTo-Json -Depth 10
$configJson | Set-Content $configFile -Encoding UTF8

Write-Host ""
Write-Host "✅ 설정 완료!" -ForegroundColor Green
Write-Host ""
Write-Host "다음 단계:" -ForegroundColor Cyan
Write-Host "  1. Claude Desktop을 완전히 종료합니다 (작업 관리자에서 확인)" -ForegroundColor White
Write-Host "  2. Claude Desktop을 다시 시작합니다" -ForegroundColor White
Write-Host "  3. Claude에게 물어보세요: '사용 가능한 도구가 뭐야?'" -ForegroundColor White
Write-Host ""
Write-Host "등록된 도구:" -ForegroundColor Cyan

# tools 디렉토리의 .tool.yaml 파일 나열
$toolsDir = "$PSScriptRoot\tools"
if (Test-Path $toolsDir) {
    $toolFiles = Get-ChildItem "$toolsDir\*.tool.yaml"
    foreach ($toolFile in $toolFiles) {
        Write-Host "  - $($toolFile.Name)" -ForegroundColor White
    }
}

Write-Host ""
Write-Host "설정 파일 위치: $configFile" -ForegroundColor Gray
Write-Host "서버 로그 위치: $PSScriptRoot\mcp-dynamic-server.log" -ForegroundColor Gray
