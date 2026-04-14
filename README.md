# MPSEP

**MPSEP (Mail PDF Save, Edit, and Print)**  
Windows desktop automation app that detects mail PDF attachments, applies stamp overlays, and prints documents automatically.

## Overview

MPSEP is designed for small-team office workflows where PDF documents arrive by email and must be stamped, saved, and printed quickly with minimal manual work.

## Key Features

- IMAP mailbox search and PDF attachment download
- Duplicate-safe file saving and processing history
- Stamp / stamp-block overlay on PDF documents
- Automatic printing with configured Windows printer
- Tray-based desktop operation
- Manifest-based in-app update flow
- Home-server release hosting and download stats

## Tech Stack

- Python 3.12
- PyQt6
- PyMuPDF (fitz)
- pywin32
- PyInstaller
- Inno Setup

## Project Structure

```text
app/
  core/        # mail fetcher, stamp engine, printer, updater
  ui/          # main window and dialogs
  models/      # config/profile/history models
  utils/       # paths, logger, crypto, autostart, single instance
deploy/        # home-server deploy templates and ops docs
scripts/       # build, deploy, manifest, and operations scripts
tests/         # pytest suite
```

## Local Development

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
pip install -r requirements-dev.txt
python -m pytest -q tests
```

## Build & Release

- Build executable: PyInstaller
- Build installer: Inno Setup (`scripts/build_installer.ps1`)
- Deploy release: `scripts/deploy_release.ps1`
- Update endpoint: `https://mpsep-updates.cellestasoft.com/manifest.json`

## Git Operation Policy

- Primary operational remote: **Gitea**
- Secondary mirror/public remote: **GitHub**
- One-way mirror policy and server scripts:
  - `deploy/home-server/mpsep-git-ops-policy.md`
  - `deploy/home-server/git-mirror/README.md`

## Documents

- Development guide (local doc): `Docs/MPSEP_Development_Guide.md`

## License

This repository is currently operated as a public project reference.
Commercial redistribution policy is not defined yet.
