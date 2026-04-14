# MPSEP

**MPSEP = Mail PDF Save, Edit, Print**

KR: MPSEP는 메일 PDF 첨부파일을 자동으로 수집하고, 도장(또는 결재란)을 합성한 뒤 인쇄까지 처리하는 Windows 데스크톱 자동화 앱입니다.  
EN: MPSEP is a Windows desktop automation app that fetches PDF attachments from mail, applies stamp overlays, and prints them automatically.

## Current Status / 현재 상태

- Client baseline: **v0.9.7**
- Update endpoint: `https://mpsep-updates.cellestasoft.com/manifest.json`
- Update flow: in-app update (download → hash verify → install → auto-restart)
- Release hosting: home server + Cloudflare tunnel/domain

## Core Features / 핵심 기능

- IMAP search and PDF attachment download
- Duplicate-safe save + processing history
- Stamp / stamp-block overlay on PDF
- Windows printer integration (auto or selected printer)
- Tray-based operation + single-instance guard
- In-app updater with manifest + SHA-256 validation
- Incident rollback support (server manifest rollback + client reinstall path)

## Tech Stack / 기술 스택

- Python 3.12
- PyQt6
- PyMuPDF (fitz)
- pywin32
- APScheduler
- PyInstaller
- Inno Setup

## Repository Layout / 저장소 구조

```text
app/
  core/        # mail fetcher, stamp engine, printer, updater
  ui/          # main window, dialogs, tray, toast
  models/      # config/profile/history
  utils/       # paths, logger, crypto, autostart, single instance
deploy/        # home-server deploy templates and ops docs
scripts/       # build/deploy/manifest/ops scripts
tests/         # pytest suite
```

## Local Development / 로컬 개발

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
pip install -r requirements-dev.txt
python -m pytest -q tests
```

## Build & Release / 빌드 및 배포

```powershell
# 1) Build executable
.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean build\mpsep.spec --distpath dist_opt --workpath build\_work\mpsep

# 2) Build installer (ISCC auto-detect)
powershell -ExecutionPolicy Bypass -File .\scripts\build_installer.ps1

# 3) Deploy release to home server
powershell -ExecutionPolicy Bypass -File .\scripts\deploy_release.ps1 `
  -Version 0.9.7 `
  -InstallerPath .\build\MPSEP_Setup_v0.9.7.exe `
  -KeepLatest 5 `
  -RefreshStatsAfterDeploy:$true
```

## GitHub Release / 깃허브 릴리즈

GitHub public mirror에서도 버전 릴리즈를 남기려면:

```powershell
$env:GITHUB_TOKEN="ghp_xxx"
powershell -ExecutionPolicy Bypass -File .\scripts\create_github_release.ps1 `
  -Version 0.9.7 `
  -Repository gi-won/mpsep `
  -InstallerPath .\build\MPSEP_Setup_v0.9.7.exe `
  -ZipPath .\build\MPSEP_Setup_v0.9.7.zip
```

Notes:

- Release body에는 `manifest/exe/zip` 공개 URL이 자동 포함됩니다.
- `-InstallerPath`, `-ZipPath`를 생략하면 링크 중심 릴리즈만 생성됩니다.

## Git Policy / Git 운영 정책

- Primary source of truth: **Gitea (private/internal)**
- Public mirror: **GitHub (sanitized subset)**
- Mirror/ops docs:
  - `deploy/home-server/mpsep-git-ops-policy.md`
  - `deploy/home-server/git-mirror/README.md`

## Operations Docs / 운영 문서

- Update E2E checklist: `deploy/home-server/update-e2e-next-steps.md`
- Incident rollback runbook: `deploy/home-server/update-incident-rollback-plan.md`
- Docs sync policy (Docs ignored -> separate repo/path): `deploy/home-server/docs-sync-policy.md`
- Local development guide (ignored in git): `Docs/MPSEP_Development_Guide.md`

## License / 라이선스

This project is dual-licensed:

1. **AGPL-3.0-only** (default)
2. **Commercial license exception** from Cellestasoft

If you use MPSEP without a separate commercial contract, AGPL terms apply.

See:

- `LICENSE`
- `LICENSE-COMMERCIAL.md`
