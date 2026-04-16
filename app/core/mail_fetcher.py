"""
MPSEP Mail Fetcher — 호환 shim

실제 구현은 `app/core/mail/` 패키지로 이관되었다 (공급자 추상화, v0.9.8 Phase A).
이 모듈은 기존 import 경로
 (`app.core.mail_fetcher.fetch_pdf_attachments`, `test_connection_plain`,
  `MailAttachment`, `_build_search_criteria`, `_parse_time` 등)를 그대로 유지하기 위한
얇은 재수출 계층이다.

신규 코드는 가능하면 `app.core.mail`에서 직접 import 한다.
"""

from __future__ import annotations

from app.core.mail import download_attachments, get_provider
from app.core.mail.base import FetchResult, MailAttachment, MailProvider
from app.core.mail.imap_provider import (
    ImapMailProvider,
    _build_search_criteria,
    _connect_imap,
    _decode_mime_header,
    _extract_fetch_bytes,
    _format_imap_error,
    _parse_message_datetime,
    _parse_specific_date,
    _parse_time,
    _resolve_date_window,
    test_connection_plain,
)
from app.models.profile import Profile


def fetch_pdf_attachments(
    profile: Profile,
    processed_ids: set[str] | None = None,
    ignore_time_filter: bool = False,
) -> FetchResult:
    """프로필의 메일 설정에 맞는 공급자를 선택해 PDF 첨부파일을 수집한다."""
    provider = get_provider(profile.mail)
    return provider.fetch_pdf_attachments(
        profile.filter,
        processed_ids=processed_ids,
        ignore_time_filter=ignore_time_filter,
    )


def test_connection(mail_config) -> tuple[bool, str]:
    """공급자별 연결 테스트 위임 (구버전 호환)."""
    provider = get_provider(mail_config)
    return provider.test_connection()


__all__ = [
    "FetchResult",
    "ImapMailProvider",
    "MailAttachment",
    "MailProvider",
    "_build_search_criteria",
    "_connect_imap",
    "_decode_mime_header",
    "_extract_fetch_bytes",
    "_format_imap_error",
    "_parse_message_datetime",
    "_parse_specific_date",
    "_parse_time",
    "_resolve_date_window",
    "download_attachments",
    "fetch_pdf_attachments",
    "get_provider",
    "test_connection",
    "test_connection_plain",
]
