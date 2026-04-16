from __future__ import annotations

from dataclasses import dataclass
import json
import os
import re
import subprocess
import tempfile
import textwrap
import hashlib
import zipfile
from typing import Callable
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from app.utils.logger import get_logger
from app.utils.paths import get_appdata_dir

logger = get_logger("MPSEP.updater")


@dataclass
class UpdateInfo:
    available: bool
    latest_version: str = ""
    download_url: str = ""
    download_url_zip: str = ""
    sha256: str = ""
    zip_sha256: str = ""
    notes: str = ""
    error: str = ""
    stable_version: str = ""
    rollback_url: str = ""


@dataclass
class RollbackInfo:
    """Operator-designated safe version to fall back to on incident.

    Populated from ``stable_version`` and ``rollback_url`` manifest fields.
    ``available`` is true when both are present and the stable version differs
    from the caller's current version (i.e. a meaningful rollback is possible).
    """

    available: bool
    stable_version: str = ""
    rollback_url: str = ""
    error: str = ""


def _build_request(url: str) -> Request:
    return Request(
        url,
        headers={
            "User-Agent": "MPSEP-Updater/1.0 (+https://cellestasoft.com)",
            "Accept": "application/json,application/octet-stream,*/*",
        },
    )


def parse_version(version: str) -> tuple[int, ...]:
    parts: list[int] = []
    for token in version.split("."):
        m = re.match(r"(\d+)", token)
        parts.append(int(m.group(1)) if m else 0)
    return tuple(parts)


def is_newer_version(latest: str, current: str) -> bool:
    a = parse_version(latest)
    b = parse_version(current)
    max_len = max(len(a), len(b))
    a = a + (0,) * (max_len - len(a))
    b = b + (0,) * (max_len - len(b))
    return a > b


def is_same_or_newer_version(current: str, target: str) -> bool:
    """True when ``current`` is equal to or newer than ``target``.

    This is useful for post-update verification where strict string equality
    is too brittle (e.g. metadata suffix differences).
    """
    if not target:
        return False
    return not is_newer_version(target, current)


def check_for_updates(
    current_version: str,
    manifest_url: str,
    timeout_seconds: float = 5.0,
) -> UpdateInfo:
    """Fetch version manifest and compare with current app version.

    Expected manifest schema:
    {
      "version": "0.9.1",
      "download_url": "https://...",
      "notes": "..."
    }
    """
    if not manifest_url:
        return UpdateInfo(available=False)

    try:
        with urlopen(_build_request(manifest_url), timeout=timeout_seconds) as resp:
            payload = resp.read().decode("utf-8", errors="replace")
        data = json.loads(payload)
    except Exception as exc:
        logger.warning("업데이트 확인 실패: %s", exc)
        return UpdateInfo(available=False, error=str(exc))

    latest = str(data.get("version", "")).strip()
    if not latest:
        return UpdateInfo(available=False)

    stable_version = str(data.get("stable_version", "")).strip()
    rollback_url = str(data.get("rollback_url", "")).strip()

    if is_newer_version(latest, current_version):
        return UpdateInfo(
            available=True,
            latest_version=latest,
            download_url=str(data.get("download_url", "")).strip(),
            download_url_zip=str(data.get("download_url_zip", "")).strip(),
            sha256=str(data.get("sha256", "")).strip().lower(),
            zip_sha256=str(data.get("zip_sha256", "")).strip().lower(),
            notes=str(data.get("notes", "")).strip(),
            stable_version=stable_version,
            rollback_url=rollback_url,
        )
    return UpdateInfo(
        available=False,
        latest_version=latest,
        stable_version=stable_version,
        rollback_url=rollback_url,
    )


def fetch_rollback_info(
    current_version: str,
    manifest_url: str,
    timeout_seconds: float = 5.0,
) -> RollbackInfo:
    """Read ``stable_version``/``rollback_url`` from the manifest.

    Used by the client "reinstall stable version" flow. Separate from
    :func:`check_for_updates` because a rollback may be desired even when
    no newer version is advertised (e.g. user already on a bad release).
    """
    if not manifest_url:
        return RollbackInfo(available=False)
    try:
        with urlopen(_build_request(manifest_url), timeout=timeout_seconds) as resp:
            payload = resp.read().decode("utf-8", errors="replace")
        data = json.loads(payload)
    except Exception as exc:
        logger.warning("rollback 정보 조회 실패: %s", exc)
        return RollbackInfo(available=False, error=str(exc))

    stable_version = str(data.get("stable_version", "")).strip()
    rollback_url = str(data.get("rollback_url", "")).strip()
    if not stable_version or not rollback_url:
        return RollbackInfo(available=False, stable_version=stable_version, rollback_url=rollback_url)
    # Meaningful only if different from the caller's current version.
    if current_version and stable_version == current_version.strip():
        return RollbackInfo(available=False, stable_version=stable_version, rollback_url=rollback_url)
    return RollbackInfo(available=True, stable_version=stable_version, rollback_url=rollback_url)


def _suggest_installer_filename(download_url: str) -> str:
    base = _suggest_asset_filename(download_url)
    if not base.lower().endswith(".exe"):
        base = f"{base}.exe"
    return base


def _suggest_asset_filename(download_url: str) -> str:
    path = urlsplit(download_url).path
    return os.path.basename(path) or "MPSEP_Update.bin"


def download_update_asset(
    download_url: str,
    timeout_seconds: float = 20.0,
    progress_callback: Callable[[int, int], None] | None = None,
) -> str:
    """Download update asset (.exe or .zip) and return local file path."""
    if not download_url:
        raise ValueError("download_url is empty")

    updates_dir = os.path.join(get_appdata_dir(), "updates")
    os.makedirs(updates_dir, exist_ok=True)
    filename = _suggest_asset_filename(download_url)
    target_path = os.path.join(updates_dir, filename)

    logger.info("업데이트 다운로드 시작: %s", download_url)
    with urlopen(_build_request(download_url), timeout=timeout_seconds) as resp:
        total_size = int(resp.headers.get("Content-Length", "0") or "0")
        read_size = 0
        chunk_size = 1024 * 1024
        with open(target_path, "wb") as f:
            while True:
                chunk = resp.read(chunk_size)
                if not chunk:
                    break
                f.write(chunk)
                read_size += len(chunk)
                if progress_callback:
                    progress_callback(read_size, total_size)

    if progress_callback:
        progress_callback(read_size, total_size)
    logger.info("업데이트 다운로드 완료: %s (%d bytes)", target_path, read_size)
    return target_path


def download_update_installer(
    download_url: str,
    timeout_seconds: float = 20.0,
) -> str:
    """Backward-compatible wrapper for installer download."""
    return download_update_asset(download_url=download_url, timeout_seconds=timeout_seconds)


def extract_installer_from_zip(zip_path: str) -> str:
    if not zip_path.lower().endswith(".zip"):
        raise ValueError("zip_path must be .zip file")

    if not os.path.isfile(zip_path):
        raise FileNotFoundError(f"ZIP not found: {zip_path}")

    extract_root = os.path.join(get_appdata_dir(), "updates", "extracted")
    os.makedirs(extract_root, exist_ok=True)

    zip_name = os.path.splitext(os.path.basename(zip_path))[0]
    target_dir = os.path.join(extract_root, zip_name)
    os.makedirs(target_dir, exist_ok=True)

    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(target_dir)

    candidates: list[str] = []
    for root, _, files in os.walk(target_dir):
        for file_name in files:
            if file_name.lower().endswith(".exe"):
                candidates.append(os.path.join(root, file_name))

    if not candidates:
        raise RuntimeError("ZIP 안에서 실행 가능한 설치 파일(.exe)을 찾지 못했습니다.")

    # Prefer setup-like filename first for deterministic behavior.
    candidates.sort(key=lambda p: ("setup" not in os.path.basename(p).lower(), len(p)))
    return candidates[0]


def _file_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_installer_sha256(path: str, expected_sha256: str) -> bool:
    if not expected_sha256:
        return True
    actual = _file_sha256(path).lower()
    return actual == expected_sha256.strip().lower()


def _pending_update_marker_path() -> str:
    return os.path.join(get_appdata_dir(), "updates", "pending_update.marker")


def write_pending_update_marker(target_version: str) -> str:
    """Record the version the user is installing so the next launch can
    confirm completion and show a toast. Returns the marker path.
    """
    marker = _pending_update_marker_path()
    os.makedirs(os.path.dirname(marker), exist_ok=True)
    with open(marker, "w", encoding="utf-8") as f:
        f.write((target_version or "").strip())
    return marker


def consume_pending_update_marker() -> str | None:
    """Return the target version of a pending update and delete the marker.
    Returns None when no marker is present or on read error.
    """
    marker = _pending_update_marker_path()
    if not os.path.isfile(marker):
        return None
    try:
        content = open(marker, "r", encoding="utf-8").read().strip()
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("pending-update 마커 읽기 실패: %s", exc)
        content = None
    try:
        os.remove(marker)
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("pending-update 마커 삭제 실패: %s", exc)
    return content or None


def launch_silent_update_and_restart(
    installer_path: str,
    app_executable: str,
    app_pid: int,
) -> None:
    """Launch installer after current app exits, then restart app executable.

    This creates a temporary .cmd helper so the main app can exit first.
    """
    if os.name != "nt":
        raise RuntimeError("silent update helper is supported on Windows only")

    installer_abs = os.path.abspath(installer_path)
    app_abs = os.path.abspath(app_executable)
    app_program_files = os.path.join(
        os.environ.get("ProgramFiles", r"C:\Program Files"),
        "MPSEP",
        "MPSEP.exe",
    )
    app_program_files_x86 = os.path.join(
        os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
        "MPSEP",
        "MPSEP.exe",
    )
    helper_log = os.path.join(get_appdata_dir(), "updates", "update_helper.log")
    helper_path = os.path.join(
        tempfile.gettempdir(),
        f"mpsep_update_{os.getpid()}.cmd",
    )

    script = _build_update_helper_script(
        app_pid=app_pid,
        installer_abs=installer_abs,
        app_abs=app_abs,
        app_program_files=app_program_files,
        app_program_files_x86=app_program_files_x86,
        helper_log=helper_log,
    )

    with open(helper_path, "w", encoding="utf-8", newline="\r\n") as f:
        f.write(script)

    startupinfo = subprocess.STARTUPINFO()
    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startupinfo.wShowWindow = 0

    subprocess.Popen(
        ["cmd.exe", "/c", helper_path],
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW,
        startupinfo=startupinfo,
        close_fds=True,
    )


def _build_update_helper_script(
    *,
    app_pid: int,
    installer_abs: str,
    app_abs: str,
    app_program_files: str,
    app_program_files_x86: str,
    helper_log: str,
) -> str:
    return textwrap.dedent(
        f"""\
        @echo off
        setlocal
        set "TARGET_PID={app_pid}"
        set "INSTALLER={installer_abs}"
        set "APP_EXE_PRIMARY={app_abs}"
        set "APP_EXE_PROGRAMFILES={app_program_files}"
        set "APP_EXE_PROGRAMFILES_X86={app_program_files_x86}"
        set "HELPER_LOG={helper_log}"

        echo [%date% %time%] helper started>>"%HELPER_LOG%"
        echo installer="%INSTALLER%">>"%HELPER_LOG%"
        echo app_primary="%APP_EXE_PRIMARY%">>"%HELPER_LOG%"
        echo [%date% %time%] waiting for app exit (pid=%TARGET_PID%)>>"%HELPER_LOG%"
        powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -Command ^
          "try {{ Wait-Process -Id $env:TARGET_PID -Timeout 40 -ErrorAction Stop }} catch {{ }}"
        echo [%date% %time%] launching installer>>"%HELPER_LOG%"
        start "" /wait "%INSTALLER%" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART
        set "INSTALL_EXIT=%ERRORLEVEL%"
        echo installer_exit="%INSTALL_EXIT%">>"%HELPER_LOG%"
        echo [%date% %time%] installer finished, relaunching>>"%HELPER_LOG%"

        if exist "%APP_EXE_PROGRAMFILES%" (
            echo relaunch="%APP_EXE_PROGRAMFILES%">>"%HELPER_LOG%"
            start "" "%APP_EXE_PROGRAMFILES%"
            goto cleanup
        )
        if exist "%APP_EXE_PROGRAMFILES_X86%" (
            echo relaunch="%APP_EXE_PROGRAMFILES_X86%">>"%HELPER_LOG%"
            start "" "%APP_EXE_PROGRAMFILES_X86%"
            goto cleanup
        )
        if exist "%APP_EXE_PRIMARY%" (
            echo relaunch="%APP_EXE_PRIMARY%">>"%HELPER_LOG%"
            start "" "%APP_EXE_PRIMARY%"
            goto cleanup
        )

        echo [%date% %time%] relaunch target not found>>"%HELPER_LOG%"
        :cleanup
        del "%~f0"
        """
    )
