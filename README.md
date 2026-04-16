# MPSEP

**MPSEP = Mail PDF Save, Edit, Print**

KR: MPSEP는 메일 PDF 첨부파일을 자동으로 수집하고, 도장(또는 결재란)을 합성한 뒤 인쇄까지 처리하는 Windows 데스크톱 자동화 앱입니다.  
EN: MPSEP is a Windows desktop automation app that fetches PDF attachments from mail, applies stamp overlays, and prints them automatically.

## Current Status / 현재 상태

- Client baseline: **v0.9.8.5**
- In-app updater supported (auto-restart flow)

## Core Features / 핵심 기능

- IMAP search and PDF attachment download
- Duplicate-safe save + processing history
- Stamp / stamp-block overlay on PDF
- Windows printer integration (auto or selected printer)
- Modular automation pipeline per profile (step order configurable)
- Step-level ON/OFF with dependency guard
- One-click pipeline presets: `저장만`, `저장+출력`, `출력만`, `전체 단계`
- Configurable download filename template (`{date}`, `{subject}`, `{original}`, `{yyyymmdd}`, `{mmdd}`, `{yyyy}`, `{mm}`, `{dd}`)
- Tray-based operation + single-instance guard
- In-app updater with manifest + SHA-256 validation

## UX Update (2026-04) / UX 개선

- Main screen tabs: `실행`, `처리 내역`, `도구`
- Profile editor tabs: `프로필`, `메일 연결`, `메일 필터`, `폴더`, `도장`, `자동화 순서`, `인쇄`
- `자동화 순서` tab: step reorder + enable/disable + preset buttons
- `폴더` tab: per-folder filename template toggle and template help popup

## Version History / 버전 내역

- **v0.9.8** — Phase A: provider abstraction + IMAP migration (internal refactor)
- **v0.9.8.1** — Phase B: Microsoft Graph (Outlook 365 / Exchange Online) via MSAL Device Code + provider-selection UI + missing-mail banner
- **v0.9.8.2** — Phase C: MS Outlook local (pywin32 MAPI) for closed-network / Outlook-only PCs ✅
- **v0.9.8.3** — Phase D: Gmail API (Google Workspace) via OAuth2 loopback ✅
- **v0.9.8.5** — Maintenance: date-range mail filter, per-folder filename template toggle, Windows taskbar icon fix, startup console hide

## License / 라이선스

This project is dual-licensed:

1. **AGPL-3.0-only** (default)
2. **Commercial license exception** from Cellestasoft

If you use MPSEP without a separate commercial contract, AGPL terms apply.

See:

- `LICENSE`
- `LICENSE-COMMERCIAL.md`

## Contact / 문의

- Licensing/commercial inquiries: use GitHub Issues  
  `https://github.com/gi-won/mpsep/issues`
