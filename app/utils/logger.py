"""
MPSEP Logger — 일별 로그 파일 관리 (30일 자동 정리)

로그 저장 위치: %LOCALAPPDATA%/MPSEP/logs/
파일명 형식: MPSEP_2026-04-10.log
"""

import logging
import os
import sys
import glob
from datetime import datetime, timedelta

from app.utils.paths import get_log_dir

# 로그 디렉토리
LOG_DIR = get_log_dir()

LOG_RETENTION_DAYS = 30


def _ensure_log_dir():
    """로그 디렉토리가 없으면 생성"""
    os.makedirs(LOG_DIR, exist_ok=True)


def cleanup_old_logs(retention_days: int = LOG_RETENTION_DAYS):
    """retention_days일 이전의 로그 파일을 삭제"""
    _ensure_log_dir()
    cutoff = datetime.now() - timedelta(days=retention_days)
    pattern = os.path.join(LOG_DIR, "MPSEP_*.log")
    removed = 0

    for filepath in glob.glob(pattern):
        filename = os.path.basename(filepath)
        # MPSEP_2026-04-10.log 형식에서 날짜 추출
        try:
            date_str = filename.replace("MPSEP_", "").replace(".log", "")
            file_date = datetime.strptime(date_str, "%Y-%m-%d")
            if file_date < cutoff:
                os.remove(filepath)
                removed += 1
        except (ValueError, OSError):
            continue

    return removed


def get_logger(name: str = "MPSEP") -> logging.Logger:
    """
    MPSEP 전용 로거를 반환합니다.

    - 일별 로그 파일에 기록 (INFO 이상)
    - 콘솔에도 출력 (DEBUG 이상, 개발 시)
    - 30일 이전 로그 자동 정리

    Args:
        name: 로거 이름 (모듈별로 다르게 지정 가능)

    Returns:
        logging.Logger 인스턴스
    """
    logger = logging.getLogger(name)

    # 이미 핸들러가 설정된 경우 재설정 방지
    if logger.handlers:
        return logger

    logger.setLevel(logging.DEBUG)

    _ensure_log_dir()

    # 파일 핸들러 — 일별 로그 파일
    today = datetime.now().strftime("%Y-%m-%d")
    log_file = os.path.join(LOG_DIR, f"MPSEP_{today}.log")

    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setLevel(logging.INFO)
    file_formatter = logging.Formatter(
        "[%(asctime)s] %(levelname)-7s %(name)-20s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    file_handler.setFormatter(file_formatter)
    logger.addHandler(file_handler)

    # 콘솔 핸들러 — 개발/디버깅용
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.DEBUG)
    console_formatter = logging.Formatter(
        "%(levelname)-7s %(name)-15s | %(message)s"
    )
    console_handler.setFormatter(console_formatter)
    logger.addHandler(console_handler)

    # 시작 시 오래된 로그 정리
    try:
        cleanup_old_logs()
    except Exception:
        pass  # 로그 정리 실패는 무시

    return logger


if __name__ == "__main__":
    log = get_logger("MPSEP.test")
    log.debug("디버그 메시지 (콘솔에만 표시)")
    log.info("정보 메시지 — 로그 파일에도 기록됩니다")
    log.warning("경고 메시지")
    log.error("에러 메시지")
    print(f"\n로그 디렉토리: {LOG_DIR}")
    print(f"정리된 오래된 로그: {cleanup_old_logs()}개")
