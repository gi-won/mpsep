"""
MPSEP Config — 설정 관리 (JSON 로드/저장)

설정 파일 위치: %LOCALAPPDATA%/MPSEP/config.json
처리 이력(Message-ID): %LOCALAPPDATA%/MPSEP/processed_ids.json
"""

import json
import os
import threading
from typing import Optional

from app.models.profile import Profile
from app.models.history import HistoryManager, HistoryItem
from app.utils.logger import get_logger
from app.utils.paths import get_config_dir

logger = get_logger("MPSEP.config")

CONFIG_DIR = get_config_dir()
CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")
PROCESSED_IDS_FILE = os.path.join(CONFIG_DIR, "processed_ids.json")
DEFAULT_UPDATE_MANIFEST_URL = "https://mpsep-updates.cellestasoft.com/manifest.json"


class AppConfig:
    """MPSEP 전역 설정 관리자"""

    def __init__(self):
        self._lock = threading.Lock()

        # 앱 일반 설정
        self.auto_start: bool = True
        self.start_minimized: bool = True
        self.theme: str = "dark"
        self.show_notifications: bool = True
        self.check_updates_on_startup: bool = True
        self.update_manifest_url: str = DEFAULT_UPDATE_MANIFEST_URL

        # 프로필 목록
        self.profiles: list[Profile] = []

        # 처리 내역
        self.history: HistoryManager = HistoryManager()

        # 처리된 메시지 ID (중복 방지)
        self._processed_ids: set[str] = set()

    # ─── 프로필 관리 ───

    def add_profile(self, profile: Profile):
        """프로필 추가"""
        self.profiles.append(profile)
        logger.info(f"프로필 추가: {profile.name} ({profile.id})")

    def remove_profile(self, profile_id: str):
        """프로필 삭제"""
        self.profiles = [p for p in self.profiles if p.id != profile_id]
        logger.info(f"프로필 삭제: {profile_id}")

    def get_profile(self, profile_id: str) -> Optional[Profile]:
        """ID로 프로필 조회"""
        for p in self.profiles:
            if p.id == profile_id:
                return p
        return None

    def get_active_profiles(self) -> list[Profile]:
        """활성화된 프로필만 반환"""
        return [p for p in self.profiles if p.enabled]

    # ─── 메시지 ID 중복 관리 ───

    def is_processed(self, message_id: str) -> bool:
        """이미 처리된 메일인지 확인"""
        with self._lock:
            return message_id in self._processed_ids

    def mark_processed(self, message_id: str):
        """메일을 처리 완료로 표시"""
        with self._lock:
            self._processed_ids.add(message_id)

    # ─── 로드/저장 ───

    def save(self):
        """설정을 JSON 파일에 저장"""
        with self._lock:
            os.makedirs(CONFIG_DIR, exist_ok=True)

            data = {
                "app": {
                    "auto_start": self.auto_start,
                    "start_minimized": self.start_minimized,
                    "theme": self.theme,
                    "show_notifications": self.show_notifications,
                    "check_updates_on_startup": self.check_updates_on_startup,
                    "update_manifest_url": self.update_manifest_url,
                },
                "profiles": [p.to_dict() for p in self.profiles],
                "history": self.history.to_list(),
                "processed_message_ids": sorted(self._processed_ids),
            }

            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)

            # 하위 호환을 위해 별도 파일도 유지
            self._save_processed_ids()

            logger.info(f"설정 저장 완료: {CONFIG_FILE}")

    def load(self):
        """JSON 파일에서 설정 로드"""
        if not os.path.exists(CONFIG_FILE):
            logger.info("설정 파일 없음 — 기본 설정 사용")
            return

        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)

            # 앱 설정
            app_data = data.get("app", {})
            self.auto_start = app_data.get("auto_start", True)
            self.start_minimized = app_data.get("start_minimized", True)
            self.theme = app_data.get("theme", "dark")
            self.show_notifications = app_data.get("show_notifications", True)
            self.check_updates_on_startup = app_data.get("check_updates_on_startup", True)
            self.update_manifest_url = app_data.get(
                "update_manifest_url",
                DEFAULT_UPDATE_MANIFEST_URL,
            ).strip() or DEFAULT_UPDATE_MANIFEST_URL

            # 프로필
            self.profiles = [
                Profile.from_dict(p) for p in data.get("profiles", [])
            ]

            # 처리 내역
            self.history.load_from_list(data.get("history", []))

            # 처리된 메시지 ID (신규 스키마 우선, 구버전 파일 폴백)
            ids_in_config = data.get("processed_message_ids", [])
            if isinstance(ids_in_config, list) and ids_in_config:
                self._processed_ids = set(ids_in_config)
            else:
                self._load_processed_ids()

            logger.info(
                f"설정 로드 완료: 프로필 {len(self.profiles)}개, "
                f"내역 {len(self.history.items)}건"
            )
        except (json.JSONDecodeError, KeyError, TypeError) as e:
            logger.error(f"설정 로드 실패: {e}")
            # 손상된 설정 → 백업 후 기본값
            self._backup_corrupted()

    def _save_processed_ids(self):
        """처리된 메시지 ID를 별도 파일에 저장"""
        try:
            with open(PROCESSED_IDS_FILE, "w", encoding="utf-8") as f:
                json.dump(list(self._processed_ids), f)
        except Exception as e:
            logger.error(f"처리 이력 저장 실패: {e}")

    def _load_processed_ids(self):
        """처리된 메시지 ID를 파일에서 로드"""
        if not os.path.exists(PROCESSED_IDS_FILE):
            return
        try:
            with open(PROCESSED_IDS_FILE, "r", encoding="utf-8") as f:
                ids = json.load(f)
            self._processed_ids = set(ids)
            logger.debug(f"처리 이력 로드: {len(self._processed_ids)}건")
        except Exception as e:
            logger.error(f"처리 이력 로드 실패: {e}")

    def _backup_corrupted(self):
        """손상된 설정 파일 백업"""
        if os.path.exists(CONFIG_FILE):
            backup = CONFIG_FILE + ".corrupted"
            try:
                os.replace(CONFIG_FILE, backup)
                logger.warning(f"손상된 설정 백업: {backup}")
            except OSError:
                pass

    def create_default_profile(self) -> Profile:
        """기본 프로필을 생성하여 추가"""
        profile = Profile(name="기본 자동화")
        self.add_profile(profile)
        return profile

    @property
    def config_dir(self) -> str:
        return CONFIG_DIR

    @property
    def config_file(self) -> str:
        return CONFIG_FILE


# 싱글턴 인스턴스
_config_instance: Optional[AppConfig] = None


def get_config() -> AppConfig:
    """전역 AppConfig 싱글턴 인스턴스를 반환"""
    global _config_instance
    if _config_instance is None:
        _config_instance = AppConfig()
        _config_instance.load()
    return _config_instance


if __name__ == "__main__":
    print("=== MPSEP Config 테스트 ===")

    config = AppConfig()
    print(f"설정 디렉토리: {CONFIG_DIR}")
    print(f"설정 파일: {CONFIG_FILE}")

    # 기본 프로필 생성
    p = config.create_default_profile()
    p.mail.server = "imap.example.com"
    p.mail.username = "test@example.com"
    p.filter.subject_keywords = ["테스트"]
    p.stamp.type = "stamp"

    # 도장방 프로필 추가
    p2 = Profile(name="주간리포트 결재란")
    p2.stamp.type = "stamp_block"
    p2.stamp.position_preset = "top_center"
    p2.stamp.apply_to = "first_page"
    config.add_profile(p2)

    # 내역 추가
    item = HistoryItem.create(p.id, p.name, "test_report.pdf")
    item.mark_success("D:\\완료\\test_report.pdf")
    config.history.add(item)

    # 메시지 ID 처리
    config.mark_processed("<test@example.com>")
    assert config.is_processed("<test@example.com>")
    assert not config.is_processed("<other@example.com>")

    # 저장/로드 테스트
    config.save()
    print("설정 저장 완료")

    config2 = AppConfig()
    config2.load()
    print(f"로드된 프로필 수: {len(config2.profiles)}")
    print(f"로드된 내역 수: {len(config2.history.items)}")

    for p in config2.profiles:
        print(f"  - {p.name} [{p.stamp_type_label}] {p.schedule_label}")

    print("\n✅ Config 테스트 완료")
