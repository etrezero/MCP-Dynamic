# Claude Desktop 설정 백업 스크립트
# 사용법: .\backup_claude_config.ps1

param(
    [string]$BackupDir = ".\config_backups"
)

Write-Host "`n╔════════════════════════════════════════════════╗" -ForegroundColor Cyan
Write-Host "║   Claude Desktop 설정 백업 스크립트             ║" -ForegroundColor Cyan
Write-Host "╚════════════════════════════════════════════════╝" -ForegroundColor Cyan

# 설정 파일 경로
$configPath = "$env:APPDATA\Claude\claude_desktop_config.json"

# 백업 디렉토리 생성
if (-not (Test-Path $BackupDir)) {
    New-Item -ItemType Directory -Path $BackupDir -Force | Out-Null
    Write-Host "`n✓ 백업 디렉토리 생성: $BackupDir" -ForegroundColor Green
}

# 타임스탬프 생성
$timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$backupFile = Join-Path $BackupDir "claude_desktop_config_$timestamp.json"

# 원본 파일 확인
if (-not (Test-Path $configPath)) {
    Write-Host "`n❌ 오류: Claude Desktop 설정 파일을 찾을 수 없습니다." -ForegroundColor Red
    Write-Host "   경로: $configPath" -ForegroundColor Yellow
    exit 1
}

# 백업 실행
try {
    Copy-Item -Path $configPath -Destination $backupFile -Force
    
    Write-Host "`n✅ 백업 완료!" -ForegroundColor Green
    Write-Host "`n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━" -ForegroundColor Gray
    Write-Host "📁 원본: $configPath" -ForegroundColor Cyan
    Write-Host "💾 백업: $backupFile" -ForegroundColor Yellow
    Write-Host "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━" -ForegroundColor Gray
    
    # 파일 정보
    $fileInfo = Get-Item $backupFile
    Write-Host "`n📊 백업 파일 정보:" -ForegroundColor Cyan
    Write-Host "   파일명: $($fileInfo.Name)"
    Write-Host "   크기: $($fileInfo.Length) bytes"
    Write-Host "   생성: $($fileInfo.CreationTime)"
    
    # 설정 내용 미리보기
    Write-Host "`n📋 설정 내용 (미리보기):" -ForegroundColor Cyan
    $config = Get-Content $backupFile -Raw -Encoding UTF8 | ConvertFrom-Json
    $serverCount = ($config.mcpServers | Get-Member -MemberType NoteProperty).Count
    Write-Host "   등록된 MCP 서버: $serverCount 개"
    
    foreach ($server in $config.mcpServers.PSObject.Properties) {
        Write-Host "   • $($server.Name)" -ForegroundColor Yellow
    }
    
    # 기존 백업 개수
    $backupCount = (Get-ChildItem -Path $BackupDir -Filter "*.json").Count
    Write-Host "`n📦 총 백업 개수: $backupCount" -ForegroundColor Cyan
    
    # 오래된 백업 정리 (30개 이상 시)
    if ($backupCount -gt 30) {
        Write-Host "`n⚠️  백업 파일이 30개를 초과했습니다. 오래된 파일을 정리합니다..." -ForegroundColor Yellow
        Get-ChildItem -Path $BackupDir -Filter "*.json" | 
            Sort-Object LastWriteTime | 
            Select-Object -First ($backupCount - 30) | 
            Remove-Item -Force
        Write-Host "   ✓ 정리 완료" -ForegroundColor Green
    }
    
    Write-Host "`n✨ 백업이 완료되었습니다!`n" -ForegroundColor Green
    
} catch {
    Write-Host "`n❌ 백업 실패: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
