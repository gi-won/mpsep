from typing import Optional

from PyQt6.QtCore import QObject, pyqtSignal

from app.models.config import get_config
from app.utils.logger import get_logger

logger = get_logger("MPSEP.notifier")


class NotifierSignals(QObject):
    """
    모든 스레드에서 알림 요청을 메인 스레드로 안전하게 전달하기 위한 PyQt 시그널.
    (title, message, alert_type, launch_folder)
    - alert_type: "success", "error", "info"
    """
    show_toast = pyqtSignal(str, str, str, str)


# 전역 싱글턴 시그널
signals = NotifierSignals()


def notify_success(
    filename: str,
    output_folder: Optional[str] = None,
):
    """처리 완료 알림"""
    config = get_config()
    if not config.show_notifications:
        return

    title = "MPSEP 처리 완료"
    message = f"{filename} — 인쇄됨"
    folder = output_folder or ""
    
    signals.show_toast.emit(title, message, "success", folder)
    logger.info(f"성공 알림 발송: {filename}")


def notify_failure(
    filename: str,
    error: str,
    output_folder: Optional[str] = None,
):
    """처리 실패 알림"""
    config = get_config()
    if not config.show_notifications:
        # 알림이 꺼져 있더라도, 실패 건은 로그를 기록합니다.
        logger.warning(f"[알림무시됨] 실패 알림 대기: {filename} — {error}")
        return

    title = "MPSEP 처리 실패"
    message = f"{filename} — {error}"
    folder = output_folder or ""
    
    signals.show_toast.emit(title, message, "error", folder)
    logger.warning(f"실패 알림 발송: {filename} — {error}")


def notify_info(title: str, message: str):
    """일반 정보 알림"""
    config = get_config()
    if not config.show_notifications:
        return
        
    signals.show_toast.emit(title, message, "info", "")
    logger.debug(f"정보 알림 발송: {title}")
