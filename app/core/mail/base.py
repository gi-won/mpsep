"""
MPSEP Mail Provider — 공통 추상화

모든 메일 공급자(IMAP, Microsoft Graph, MAPI, Gmail)는 `MailProvider`를 구현한다.
파이프라인/UI는 구체 공급자를 직접 참조하지 않고 이 ABC만 바라본다.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime

from app.models.profile import FilterConfig, MailConfig


@dataclass
class MailAttachment:
    """메일 첨부파일 정보 (공급자 무관 공용 타입)."""

    message_id: str
    subject: str
    sender: str
    date: datetime
    filename: str
    data: bytes


@dataclass
class FetchResult:
    """메일 검색 결과."""

    attachments: list[MailAttachment] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    total_mails_checked: int = 0


class MailProvider(ABC):
    """메일 공급자 공통 인터페이스."""

    provider_id: str = ""

    def __init__(self, mail_config: MailConfig):
        self.config = mail_config

    @abstractmethod
    def test_connection(self) -> tuple[bool, str]:
        """연결/인증 상태를 확인한다. (성공 여부, 사용자 메시지)."""

    @abstractmethod
    def fetch_pdf_attachments(
        self,
        filter_config: FilterConfig,
        processed_ids: set[str] | None = None,
        ignore_time_filter: bool = False,
    ) -> FetchResult:
        """필터 조건에 맞는 PDF 첨부파일을 조회한다."""
