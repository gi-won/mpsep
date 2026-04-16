from __future__ import annotations

from datetime import datetime, time
from typing import Callable, Optional

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger

from app.models.config import AppConfig
from app.models.profile import Profile
from app.utils.logger import get_logger

logger = get_logger("MPSEP.scheduler")


class ProfileScheduler:
    """프로필별 폴링 스케줄 등록/해제 관리."""

    def __init__(self, config: AppConfig, run_callback: Callable[[Profile], None]):
        self.config = config
        self.run_callback = run_callback
        self.scheduler = BackgroundScheduler(timezone="Asia/Seoul")

    def start(self) -> None:
        if not self.scheduler.running:
            self.scheduler.start()
            logger.info("스케줄러 시작")
        self.reload_jobs()

    def stop(self) -> None:
        if self.scheduler.running:
            self.scheduler.shutdown(wait=False)
            logger.info("스케줄러 중지")

    def reload_jobs(self) -> None:
        self.scheduler.remove_all_jobs()

        for profile in self.config.get_active_profiles():
            minutes = max(1, int(profile.filter.poll_interval_minutes or 5))
            self.scheduler.add_job(
                self._run_if_in_window,
                trigger=IntervalTrigger(minutes=minutes),
                args=[profile.id],
                id=f"profile_{profile.id}",
                replace_existing=True,
                max_instances=1,
                coalesce=True,
            )
            logger.info(
                "스케줄 등록: %s (%d분 간격, %s~%s)",
                profile.name,
                minutes,
                profile.filter.time_start,
                profile.filter.time_end,
            )

    def run_now_all(self) -> None:
        for profile in self.config.get_active_profiles():
            self.run_callback(profile)

    def _run_if_in_window(self, profile_id: str) -> None:
        profile = self.config.get_profile(profile_id)
        if not profile or not profile.enabled:
            return
        if _is_now_in_window(profile.filter.time_start, profile.filter.time_end):
            logger.info("스케줄 실행: %s", profile.name)
            self.run_callback(profile)


def _parse_hhmm(value: str) -> time:
    """'HH:MM' 문자열을 time 객체로 변환. 잘못된 형식이면 09:00 반환."""
    try:
        parts = value.strip().split(":")
        h, m = int(parts[0]), int(parts[1]) if len(parts) > 1 else 0
        return time(hour=max(0, min(23, h)), minute=max(0, min(59, m)))
    except (ValueError, IndexError):
        logger.warning("시간 형식 오류 '%s' → 기본값 09:00 사용", value)
        return time(9, 0)


def _is_now_in_window(start_hhmm: str, end_hhmm: str, now: Optional[datetime] = None) -> bool:
    now = now or datetime.now()
    current = now.time()
    start_t = _parse_hhmm(start_hhmm)
    end_t = _parse_hhmm(end_hhmm)

    if start_t <= end_t:
        return start_t <= current <= end_t
    return current >= start_t or current <= end_t
