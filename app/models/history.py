"""
MPSEP History — 처리 내역 데이터 모델

최근 10건의 처리 내역을 관리합니다.
"""

from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Optional

MAX_HISTORY_ITEMS = 10


@dataclass
class HistoryItem:
    """하나의 처리 내역 항목"""
    timestamp: str = ""
    profile_id: str = ""
    profile_name: str = ""
    filename: str = ""
    status: str = "pending"  # "pending" | "success" | "failed"
    error_message: str = ""
    steps_completed: list[str] = field(default_factory=list)
    output_path: str = ""  # 완료 파일 경로 (폴더 열기용)

    @classmethod
    def create(
        cls,
        profile_id: str,
        profile_name: str,
        filename: str,
    ) -> "HistoryItem":
        """새 내역 항목 생성 (현재 시각 자동 설정)"""
        return cls(
            timestamp=datetime.now().isoformat(timespec="seconds"),
            profile_id=profile_id,
            profile_name=profile_name,
            filename=filename,
            status="pending",
            steps_completed=[],
        )

    def mark_step(self, step: str):
        """처리 단계 완료 표시"""
        if step not in self.steps_completed:
            self.steps_completed.append(step)

    def mark_success(self, output_path: str = ""):
        """처리 성공으로 표시"""
        self.status = "success"
        self.output_path = output_path

    def mark_failed(self, error: str):
        """처리 실패로 표시"""
        self.status = "failed"
        self.error_message = error

    @property
    def is_success(self) -> bool:
        return self.status == "success"

    @property
    def is_failed(self) -> bool:
        return self.status == "failed"

    @property
    def display_status(self) -> str:
        if self.filename == "새 문서 없음":
            return "대상 없음"
        
        # 보류 혹은 처리 중일 경우, 가장 최근 진행된 스텝 표기
        labels = {
            "fetch": "검색 완료",
            "download": "저장 완료",
            "stamp": "도장 완료",
            "save": "합성 저장 완료",
            "print": "출력 중"
        }
        
        last_step_text = ""
        if self.steps_completed:
            last_step = self.steps_completed[-1]
            last_step_text = labels.get(last_step, "")

        if self.status == "success":
            return "최종 출력 완료"
        elif self.status == "failed":
            return f"실패 ({last_step_text})" if last_step_text else "오류 발생"
        
        return last_step_text if last_step_text else "대기 중"

    @property
    def display_time(self) -> str:
        """UI 표시용 시각 (MM/DD HH:MM)"""
        try:
            dt = datetime.fromisoformat(self.timestamp)
            return dt.strftime("%m/%d %H:%M")
        except (ValueError, TypeError):
            return self.timestamp[:16]

    @property
    def status_icon(self) -> str:
        """UI 표시용 상태 아이콘"""
        icons = {"success": "✅", "failed": "❌", "pending": "⏳"}
        return icons.get(self.status, "❓")

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "HistoryItem":
        return cls(**data)


class HistoryManager:
    """처리 내역 관리자 — 최근 N건 유지"""

    def __init__(self, max_items: int = MAX_HISTORY_ITEMS):
        self.max_items = max_items
        self.items: list[HistoryItem] = []

    def add(self, item: HistoryItem):
        """내역 추가 (최대 개수 초과 시 오래된 항목 제거)"""
        self.items.insert(0, item)  # 최신 항목이 앞으로
        if len(self.items) > self.max_items:
            self.items = self.items[:self.max_items]

    def get_by_index(self, index: int) -> Optional[HistoryItem]:
        """인덱스로 내역 조회"""
        if 0 <= index < len(self.items):
            return self.items[index]
        return None

    def get_failed_items(self) -> list[HistoryItem]:
        """실패한 내역만 반환"""
        return [item for item in self.items if item.is_failed]

    def to_list(self) -> list[dict]:
        """JSON 직렬화용"""
        return [item.to_dict() for item in self.items]

    def load_from_list(self, data: list[dict]):
        """JSON 역직렬화"""
        self.items = [HistoryItem.from_dict(d) for d in data[:self.max_items]]

    def clear(self):
        """내역 초기화"""
        self.items.clear()


if __name__ == "__main__":
    print("=== MPSEP History 테스트 ===")

    mgr = HistoryManager(max_items=3)

    # 내역 추가 테스트
    for i in range(5):
        item = HistoryItem.create("p001", "일일보고서", f"report_{i}.pdf")
        if i % 2 == 0:
            item.mark_step("fetch")
            item.mark_step("download")
            item.mark_step("stamp")
            item.mark_step("print")
            item.mark_success(f"D:\\완료\\report_{i}.pdf")
        else:
            item.mark_step("fetch")
            item.mark_failed("인쇄 실패: 프린터 오프라인")
        mgr.add(item)

    print(f"전체 내역: {len(mgr.items)}건 (max 3)")
    for item in mgr.items:
        print(f"  {item.display_time} {item.filename} {item.status_icon} {item.status}")

    # 실패 내역
    failed = mgr.get_failed_items()
    print(f"\n실패 내역: {len(failed)}건")

    # 직렬화/역직렬화
    data = mgr.to_list()
    mgr2 = HistoryManager()
    mgr2.load_from_list(data)
    assert len(mgr2.items) == len(mgr.items)

    print("\n✅ History 테스트 완료")
