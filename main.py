from __future__ import annotations

import argparse
import ctypes
import os
import sys

from PyQt6.QtCore import QTimer
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication, QMessageBox

from app.core.notifier import notify_info
from app.core.printer import get_default_printer, get_available_printers
from app.core.scheduler import ProfileScheduler
from app.core.updater import consume_pending_update_marker, is_same_or_newer_version
from app.models.config import get_config
from app.ui.main_window import MainWindow
from app.ui.tray_icon import MpsepTrayIcon
from app.utils.autostart import set_autostart
from app.utils.file_utils import resource_path
from app.utils.logger import get_logger
from app.utils.single_instance import (
    acquire_single_instance,
    activate_existing_window,
)
from app.version import __version__
logger = get_logger("MPSEP.main")
WINDOWS_APP_ID = "CellestaSoft.MPSEP"


def _ensure_default_profile(config):
    if config.profiles:
        # 기존 프로필들의 저장 폴더가 없으면 생성
        _ensure_profile_folders(config)
        return
    profile = config.create_default_profile()
    profile.name = "기본 자동화"
    profile.paths.download_folder = os.path.join(config.config_dir, "downloads")
    profile.paths.output_folder = os.path.join(config.config_dir, "output")
    config.save()
    _ensure_profile_folders(config)


def _ensure_profile_folders(config):
    """모든 프로필의 수신 폴더와 완료 폴더를 생성합니다."""
    for profile in config.profiles:
        for folder in (profile.paths.download_folder, profile.paths.output_folder):
            if folder:
                try:
                    os.makedirs(folder, exist_ok=True)
                    logger.debug("폴더 확인/생성: %s", folder)
                except OSError as e:
                    logger.warning("폴더 생성 실패: %s — %s", folder, e)


def _validate_printer() -> tuple[bool, str]:
    """
    시스템에서 사용 가능한 프린터를 확인합니다.

    Returns:
        (프린터 사용 가능 여부, 상태 메시지)
    """
    if sys.platform != "win32":
        return True, "비-Windows 환경 — 프린터 검증 생략"

    printers = get_available_printers()
    if not printers:
        return False, "사용 가능한 프린터를 찾을 수 없습니다."

    default = get_default_printer()
    if default:
        logger.info("기본 프린터 확인: %s (총 %d개 프린터)", default, len(printers))
        return True, f"기본 프린터: {default} (총 {len(printers)}개 사용 가능)"
    else:
        logger.warning("기본 프린터가 설정되지 않았습니다. 사용 가능한 프린터: %d개", len(printers))
        return True, f"프린터 {len(printers)}개 사용 가능 (기본 프린터 미설정)"


def _load_stylesheet(app: QApplication) -> None:
    """다크 모드 스타일시트를 로드합니다."""
    qss_path = resource_path("resources", "styles", "dark.qss")

    if os.path.exists(qss_path):
        with open(qss_path, "r", encoding="utf-8") as f:
            qss = f.read()
        # QSS url() 내 상대경로를 절대경로로 치환 (PyInstaller 번들 호환)
        icons_dir = resource_path("resources", "icons").replace("\\", "/")
        qss = qss.replace("url(resources/icons/", f"url({icons_dir}/")
        app.setStyleSheet(qss)
        logger.info("다크 모드 스타일시트 로드 완료: %s", qss_path)
    else:
        logger.warning("스타일시트를 찾을 수 없습니다: %s", qss_path)


def _notify_post_update() -> None:
    """Surface an update-completion toast once per applied update.

    Triggered by a marker file written by the updater just before the app quit
    for install. On the next launch we compare the marker's target version
    against the running ``__version__`` and show an appropriate toast.
    """
    target = consume_pending_update_marker()
    if not target:
        return

    def _show() -> None:
        logger.info("post-update marker check: target=%s current=%s", target, __version__)
        if is_same_or_newer_version(__version__, target):
            notify_info("MPSEP 업데이트 완료", f"v{__version__} 적용됨.")
        else:
            logger.warning("post-update mismatch: target=%s current=%s", target, __version__)
            notify_info(
                "MPSEP 업데이트",
                f"업데이트 미반영 감지 — 예상 v{target}, 현재 v{__version__}.",
            )

    # Small delay so the toast manager/tray is fully up.
    QTimer.singleShot(1500, _show)


def _set_windows_app_id() -> None:
    """작업표시줄 아이콘 그룹화를 위한 Windows AppUserModelID를 설정한다."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(WINDOWS_APP_ID)
    except Exception:
        logger.warning("AppUserModelID 설정 실패", exc_info=True)


def _hide_console_window() -> None:
    """Windows에서 python.exe로 실행되더라도 콘솔 창을 숨긴다."""
    if sys.platform != "win32":
        return
    if os.environ.get("MPSEP_SHOW_CONSOLE", "").strip() == "1":
        return
    try:
        hwnd = ctypes.windll.kernel32.GetConsoleWindow()
        if hwnd:
            # 0 = SW_HIDE
            ctypes.windll.user32.ShowWindow(hwnd, 0)
    except Exception:
        logger.warning("콘솔 숨김 처리 실패", exc_info=True)


def main() -> int:
    if not acquire_single_instance():
        # 트레이 상주 앱 특성상 창 제목 매칭이 실패할 수 있으므로
        # 기존 인스턴스 활성화 시도 후 조용히 종료한다.
        activate_existing_window("MPSEP")
        return 0

    parser = argparse.ArgumentParser(description="MPSEP")
    parser.add_argument("--minimized", action="store_true", help="start minimized to tray")
    args = parser.parse_args()

    _set_windows_app_id()
    _hide_console_window()
    app = QApplication(sys.argv)
    app.setApplicationName("MPSEP")
    app.setOrganizationName("Cellesta soft")
    app.setQuitOnLastWindowClosed(False)

    config = get_config()

    # 다크 모드 적용
    if config.theme == "dark":
        _load_stylesheet(app)
    _ensure_default_profile(config)

    try:
        set_autostart(config.auto_start)
    except Exception as exc:
        QMessageBox.warning(None, "MPSEP", f"자동 시작 설정 반영 실패: {exc}")

    # 프린터 상태 검증
    printer_ok, printer_msg = _validate_printer()
    if not printer_ok:
        QMessageBox.warning(
            None,
            "MPSEP — 프린터 경고",
            f"⚠️ {printer_msg}\n\n인쇄 기능을 사용하려면 프린터를 연결하거나 설치하세요.",
        )
        logger.warning("프린터 검증 실패: %s", printer_msg)
    else:
        logger.info("프린터 검증 완료: %s", printer_msg)

    window = MainWindow(config)

    icon_path = resource_path("resources", "icons", "app.ico")
    if not os.path.exists(icon_path):
        icon_path = resource_path("resources", "icons", "tray.ico")
    tray_icon = QIcon(icon_path) if os.path.exists(icon_path) else app.style().standardIcon(
        app.style().StandardPixmap.SP_ComputerIcon
    )
    app.setWindowIcon(tray_icon)

    tray = MpsepTrayIcon(tray_icon)
    tray.setToolTip("MPSEP")
    tray.show()

    scheduler = ProfileScheduler(config, lambda p: window.run_profile_by_id(p.id))
    scheduler.start()

    tray.open_requested.connect(window.show_from_tray)
    tray.run_all_requested.connect(window.run_all_profiles)
    tray.settings_requested.connect(window.open_settings)

    from app.ui.toast_widget import ToastManager, set_toast_manager
    toast_manager = ToastManager(app)
    set_toast_manager(toast_manager)

    def quit_app() -> None:
        scheduler.stop()
        tray.hide()
        app.quit()

    tray.quit_requested.connect(quit_app)

    window.minimize_to_tray = tray.isVisible()
    start_minimized = args.minimized or config.start_minimized

    if start_minimized:
        QTimer.singleShot(
            700,
            lambda: notify_info("MPSEP", "앱이 윈도우 작업 표시줄 트레이에서 작동중 입니다."),
        )
    else:
        window.show()

    # Post-update completion notice: if the previous session flagged a pending
    # update, confirm it landed and inform the user (success / mismatch).
    _notify_post_update()

    code = app.exec()
    scheduler.stop()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
