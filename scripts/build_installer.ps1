param(
    [string]$IssPath = ".\build\installer.iss",
    [string]$IsccPath = "",
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

function Resolve-IsccPath {
    param([string]$ExplicitPath)

    if ($ExplicitPath) {
        if (-not (Test-Path -LiteralPath $ExplicitPath)) {
            throw "ISCC.exe not found at explicit path: $ExplicitPath"
        }
        return (Resolve-Path -LiteralPath $ExplicitPath).Path
    }

    $envCandidates = @(
        $env:ISCC_PATH,
        $env:INNO_SETUP_ISCC
    ) | Where-Object { $_ -and $_.Trim() -ne "" }

    foreach ($p in $envCandidates) {
        if (Test-Path -LiteralPath $p) {
            return (Resolve-Path -LiteralPath $p).Path
        }
    }

    $knownCandidates = @(
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
        "C:\Program Files\Inno Setup 6\ISCC.exe",
        "C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
    )
    foreach ($p in $knownCandidates) {
        if (Test-Path -LiteralPath $p) {
            return (Resolve-Path -LiteralPath $p).Path
        }
    }

    $cmd = Get-Command "ISCC.exe" -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source -and (Test-Path -LiteralPath $cmd.Source)) {
        return (Resolve-Path -LiteralPath $cmd.Source).Path
    }

    throw @"
ISCC.exe를 찾지 못했습니다.
다음 중 하나로 설정하세요.
1) Inno Setup 설치 (사용자 권장 경로: $env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe)
2) 환경변수 설정: ISCC_PATH 또는 INNO_SETUP_ISCC
3) 스크립트 인자 사용: -IsccPath "C:\...\ISCC.exe"
"@
}

$resolvedIss = (Resolve-Path -LiteralPath $IssPath).Path
$resolvedIscc = Resolve-IsccPath -ExplicitPath $IsccPath

Write-Host "[build_installer] ISCC: $resolvedIscc" -ForegroundColor Cyan
Write-Host "[build_installer] ISS : $resolvedIss" -ForegroundColor Cyan

if ($DryRun) {
    Write-Host "[build_installer] DryRun enabled. compile skipped." -ForegroundColor Yellow
    exit 0
}

Push-Location (Split-Path -Parent $resolvedIss)
try {
    & $resolvedIscc $resolvedIss
} finally {
    Pop-Location
}

Write-Host "[build_installer] done." -ForegroundColor Green

