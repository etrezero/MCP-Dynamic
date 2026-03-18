# Claude Desktop 설정 복원 스크립트
# 사용법: .\restore_claude_config.ps1 [백업파일명]
# 예시: .\restore_claude_config.ps1 claude_desktop_config_20260209_140853.json

param(
    [string]$BackupFile = "",
    [string]$BackupDir = ".\config_backups"
)

Write-Host "`n╔════════════════════════════════════════════════╗" -ForegroundColor Cyan
Write-Host "║   Claude Desktop 설정 복원 스크립트             ║" -ForegroundColor Cyan
Write-Host "╚════════════════════════════════════════════════╝" -ForegroundColor Cyan

# 대상 경로
$configPath = "$env:APPDATA\Claude\claude_desktop_config.json"

# 백업 파일 선택
if ($BackupFile -eq "") {
    Write-Host "`n📂 사용 가능한 백업 파일:" -ForegroundColor Cyan
    $backups = Get-ChildItem -Path $BackupDir -Filter "*.json" | Sort-Object LastWriteTime -Descending
    
    if ($backups.Count -eq 0) {
        Write-Host "   ❌ 백업 파일이 없습니다." -ForegroundColor Red
        exit 1
    }
    
    for ($i = 0; $i -lt $backups.Count; $i++) {
        $file = $backups[$i]
        Write-Host "   [$i] $($file.Name) - $($file.LastWriteTime)" -ForegroundColor Yellow
    }
    
    $selection = Read-Host "`n복원할 백업 번호를 입력하세요 (0-$($backups.Count-1))"
    
    if ($selection -match '^\d+$' -and [int]$selection -lt $backups.Count) {
        $selectedBackup = $backups[[int]$selection].FullName
    } else {
        Write-Host "`n❌ 잘못된 선택입니다." -ForegroundColor Red
        exit 1
    }
} else {
    $selectedBackup = Join-Path $BackupDir $BackupFile
}

# 백업 파일 확인
if (-not (Test-Path $selectedBackup)) {
    Write-Host "`n❌ 오류: 백업 파일을 찾을 수 없습니다." -ForegroundColor Red
    Write-Host "   경로: $selectedBackup" -ForegroundColor Yellow
    exit 1
}

# 현재 설정 백업 (복원 전)
Write-Host "`n⚠️  현재 설정을 먼저 백업합니다..." -ForegroundColor Yellow
if (Test-Path $configPath) {
    $safetyBackup = Join-Path $BackupDir "claude_desktop_config_before_restore_$(Get-Date -Format 'yyyyMMdd_HHmmss').json"
    Copy-Item -Path $configPath -Destination $safetyBackup -Force
    Write-Host "   ✓ 안전 백업: $safetyBackup" -ForegroundColor Green
}

# 복원 확인
Write-Host "`n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━" -ForegroundColor Gray
Write-Host "📁 복원할 백업: $selectedBackup" -ForegroundColor Cyan
Write-Host "📍 복원 대상: $configPath" -ForegroundColor Yellow
Write-Host "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━" -ForegroundColor Gray

$confirm = Read-Host "`n복원하시겠습니까? (y/n)"

if ($confirm -ne 'y') {
    Write-Host "`n취소되었습니다." -ForegroundColor Yellow
    exit 0
}

# 복원 실행
try {
    Copy-Item -Path $selectedBackup -Destination $configPath -Force
    
    Write-Host "`n✅ 복원 완료!" -ForegroundColor Green
    Write-Host "`n⚠️  중요: Claude Desktop을 재시작하세요!`n" -ForegroundColor Yellow
    
} catch {
    Write-Host "`n❌ 복원 실패: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
