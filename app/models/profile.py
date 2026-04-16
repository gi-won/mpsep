"""
MPSEP Profile — 자동화 프로필 데이터 모델

각 프로필은 메일 필터 + 도장/도장방 설정 + 저장 경로 + 인쇄 설정의 독립적 세트입니다.
"""

from dataclasses import dataclass, field, asdict
from typing import Optional
import uuid

DEFAULT_PROCESSING_STEPS = ["download", "stamp", "save", "print"]
PROCESSING_STEP_LABELS = {
    "download": "PDF 저장",
    "stamp": "도장 합성",
    "save": "최종 저장",
    "print": "인쇄",
}


def normalize_processing_steps(value: object) -> list[str]:
    """사용자 설정 실행 순서를 안전한 기본 형태로 정규화한다."""
    if not isinstance(value, list):
        return DEFAULT_PROCESSING_STEPS.copy()

    seen: set[str] = set()
    normalized: list[str] = []
    for step in value:
        if isinstance(step, str) and step in DEFAULT_PROCESSING_STEPS and step not in seen:
            normalized.append(step)
            seen.add(step)

    for required in DEFAULT_PROCESSING_STEPS:
        if required not in seen:
            normalized.append(required)
    return normalized


def normalize_enabled_processing_steps(value: object, ordered_steps: list[str]) -> list[str]:
    """활성 단계 목록을 정규화한다. 순서는 ordered_steps를 따른다."""
    if not isinstance(value, list):
        return ordered_steps.copy()

    enabled_set: set[str] = set()
    for step in value:
        if isinstance(step, str) and step in DEFAULT_PROCESSING_STEPS:
            enabled_set.add(step)

    return [step for step in ordered_steps if step in enabled_set]


@dataclass
class MailConfig:
    """메일 서버 설정 (공급자별 필드 포함)."""
    provider: str = "imap"  # "imap" | "graph" | "mapi" | "gmail"

    # IMAP/POP3 공용
    server: str = ""
    port: int = 993
    username: str = ""
    encrypted_password: str = ""
    save_password: bool = True
    use_ssl: bool = True

    # OAuth 공용 (graph / gmail)
    oauth_account: str = ""              # 인증된 계정 이메일 (표시용)
    oauth_tenant: str = "common"         # Graph: "common" | "organizations" | tenant id
    oauth_client_id: str = ""            # 배포별 client_id 오버라이드 (비우면 기본값)
    oauth_client_secret: str = ""        # Gmail desktop app 오버라이드 (Graph는 미사용)
    oauth_token_cache_enc: str = ""      # DPAPI-Fernet 암호화된 token cache JSON

    # MAPI 전용 (Outlook 로컬)
    mapi_profile_name: str = ""          # Outlook 프로필 이름 (비우면 기본)
    mapi_store_name: str = ""            # 계정(스토어) 이름
    mapi_folder_path: str = "Inbox"      # 검색 대상 폴더 경로

    def is_configured(self) -> bool:
        """실행에 필요한 최소 메일 설정이 채워졌는지 확인한다."""
        provider = (self.provider or "imap").lower()
        if provider == "imap":
            return bool(self.server and self.username and self.encrypted_password)
        if provider == "graph":
            return bool(self.oauth_account and self.oauth_token_cache_enc)
        if provider == "mapi":
            return bool(self.mapi_folder_path)
        if provider == "gmail":
            return bool(self.oauth_account and self.oauth_token_cache_enc)
        return False


@dataclass
class FilterConfig:
    """메일 필터 조건 (AND 결합)"""
    subject_keywords: list[str] = field(default_factory=list)
    from_address: str = ""
    date_mode: str = "today"  # "today" | "yesterday" | "specific" | "range"
    specific_date: str = ""   # YYYY-MM-DD (date_mode="specific")
    range_start_date: str = ""  # YYYY-MM-DD (date_mode="range")
    range_end_date: str = ""    # YYYY-MM-DD (date_mode="range")
    full_day: bool = False    # True면 시간 필터 비활성
    time_start: str = "09:00"
    time_end: str = "10:00"
    attachment_pattern: str = "*.pdf"
    poll_interval_minutes: int = 5


@dataclass
class PathConfig:
    """파일 저장 경로"""
    download_folder: str = ""  # PDF 수신 폴더
    output_folder: str = ""    # 도장 합성 후 완료 폴더
    use_download_filename_template: bool = False
    download_filename_template: str = "{date}_{subject}_{original}"
    use_output_filename_template: bool = False
    output_filename_template: str = "{date}_{subject}_{original}"

    @classmethod
    def from_dict(cls, data: dict) -> "PathConfig":
        raw = data or {}
        legacy_template = str(raw.get("filename_template", "") or "").strip()

        use_download = bool(raw.get("use_download_filename_template", False))
        download_template = str(raw.get("download_filename_template", "") or "").strip()
        use_output = bool(raw.get("use_output_filename_template", False))
        output_template = str(raw.get("output_filename_template", "") or "").strip()

        # 하위 호환: 구버전 `filename_template`는 수신 템플릿으로 마이그레이션한다.
        if legacy_template:
            if not download_template:
                download_template = legacy_template
            if "use_download_filename_template" not in raw:
                use_download = True

        return cls(
            download_folder=str(raw.get("download_folder", "") or ""),
            output_folder=str(raw.get("output_folder", "") or ""),
            use_download_filename_template=use_download,
            download_filename_template=download_template or "{date}_{subject}_{original}",
            use_output_filename_template=use_output,
            output_filename_template=output_template or "{date}_{subject}_{original}",
        )


@dataclass
class StampConfig:
    """도장/도장방 합성 설정"""
    type: str = "stamp"                # "stamp" | "stamp_block"
    image_path: str = ""               # PNG 이미지 경로
    position_mode: str = "preset"      # "preset" | "custom"
    position_preset: str = "bottom_center"  # 프리셋 위치명
    position_x_percent: float = 50.0   # 커스텀 X 좌표 (0~100%)
    position_y_percent: float = 92.0   # 커스텀 Y 좌표 (0~100%)
    scale_percent: int = 100           # 크기 비율 (50~200%)
    apply_to: str = "last_page"        # "last_page" | "first_page" | "all_pages"

    # 프리셋 위치 → 좌표 매핑
    PRESET_POSITIONS: dict = field(default_factory=lambda: {
        "top_left":      (10.0, 5.0),
        "top_center":    (50.0, 5.0),
        "top_right":     (90.0, 5.0),
        "middle_left":   (10.0, 50.0),
        "middle_center": (50.0, 50.0),
        "middle_right":  (90.0, 50.0),
        "bottom_left":   (10.0, 92.0),
        "bottom_center": (50.0, 92.0),
        "bottom_right":  (90.0, 92.0),
    }, repr=False)

    def get_position(self) -> tuple[float, float]:
        """현재 설정의 실제 좌표(x%, y%)를 반환"""
        if self.position_mode == "preset" and self.position_preset in self.PRESET_POSITIONS:
            return self.PRESET_POSITIONS[self.position_preset]
        return (self.position_x_percent, self.position_y_percent)

    def to_dict(self) -> dict:
        """직렬화용 dict 반환 (PRESET_POSITIONS 제외)"""
        d = asdict(self)
        d.pop("PRESET_POSITIONS", None)
        return d


@dataclass
class PrintConfig:
    """인쇄 설정"""
    mode: str = "auto"               # "auto" | "advanced"
    printer_name: Optional[str] = None  # None이면 기본 프린터
    copies: int = 1
    duplex: bool = False


@dataclass
class Profile:
    """자동화 프로필 — 하나의 완전한 자동화 파이프라인 설정"""
    id: str = field(default_factory=lambda: f"profile_{uuid.uuid4().hex[:8]}")
    name: str = "새 프로필"
    enabled: bool = True
    mail: MailConfig = field(default_factory=MailConfig)
    filter: FilterConfig = field(default_factory=FilterConfig)
    paths: PathConfig = field(default_factory=PathConfig)
    stamp: StampConfig = field(default_factory=StampConfig)
    print_config: PrintConfig = field(default_factory=PrintConfig)
    processing_steps: list[str] = field(default_factory=lambda: DEFAULT_PROCESSING_STEPS.copy())
    enabled_processing_steps: list[str] = field(default_factory=lambda: DEFAULT_PROCESSING_STEPS.copy())

    def to_dict(self) -> dict:
        """JSON 직렬화용 dict"""
        ordered_steps = normalize_processing_steps(self.processing_steps)
        enabled_steps = normalize_enabled_processing_steps(self.enabled_processing_steps, ordered_steps)
        return {
            "id": self.id,
            "name": self.name,
            "enabled": self.enabled,
            "mail": asdict(self.mail),
            "filter": asdict(self.filter),
            "paths": asdict(self.paths),
            "stamp": self.stamp.to_dict(),
            "print": {
                "mode": self.print_config.mode,
                "printer_name": self.print_config.printer_name,
                "copies": self.print_config.copies,
                "duplex": self.print_config.duplex,
            },
            "processing_steps": ordered_steps,
            "enabled_processing_steps": enabled_steps,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Profile":
        """dict에서 Profile 인스턴스 생성"""
        ordered_steps = normalize_processing_steps(data.get("processing_steps"))
        return cls(
            id=data.get("id", f"profile_{uuid.uuid4().hex[:8]}"),
            name=data.get("name", "새 프로필"),
            enabled=data.get("enabled", True),
            mail=MailConfig(**data.get("mail", {})),
            filter=FilterConfig(**data.get("filter", {})),
            paths=PathConfig.from_dict(data.get("paths", {})),
            stamp=StampConfig(**{
                k: v for k, v in data.get("stamp", {}).items()
                if k != "PRESET_POSITIONS"
            }),
            print_config=PrintConfig(**data.get("print", {})),
            processing_steps=ordered_steps,
            enabled_processing_steps=normalize_enabled_processing_steps(
                data.get("enabled_processing_steps"),
                ordered_steps,
            ),
        )

    @property
    def stamp_type_label(self) -> str:
        """UI 표시용 도장 유형 라벨"""
        return "도장방" if self.stamp.type == "stamp_block" else "도장"

    @property
    def schedule_label(self) -> str:
        """UI 표시용 스케줄 라벨"""
        return f"{self.filter.time_start}~{self.filter.time_end}"


if __name__ == "__main__":
    print("=== MPSEP Profile 테스트 ===")

    # 기본 프로필 생성
    p = Profile(name="일일보고서 자동처리")
    p.mail.server = "imap.company.com"
    p.mail.username = "user@company.com"
    p.filter.subject_keywords = ["일일보고"]
    p.paths.download_folder = "D:\\Mail_PDF\\수신"
    p.paths.output_folder = "D:\\Mail_PDF\\완료"

    print(f"프로필: {p.name}")
    print(f"유형: {p.stamp_type_label}")
    print(f"스케줄: {p.schedule_label}")

    # 직렬화/역직렬화 테스트
    d = p.to_dict()
    p2 = Profile.from_dict(d)
    assert p2.name == p.name
    assert p2.mail.server == p.mail.server

    # 도장방 프로필
    p3 = Profile(name="주간리포트 결재란")
    p3.stamp.type = "stamp_block"
    p3.stamp.position_mode = "preset"
    p3.stamp.position_preset = "top_center"
    p3.stamp.apply_to = "first_page"
    print(f"\n도장방 프로필: {p3.name}")
    print(f"유형: {p3.stamp_type_label}")
    print(f"위치: {p3.stamp.get_position()}")

    print("\n✅ Profile 테스트 완료")
