"""
MPSEP Mail — 다공급자 메일 연동 패키지

공개 API:
- `get_provider(mail_config) -> MailProvider` : 공급자 팩토리
- `MailProvider`, `MailAttachment`, `FetchResult` : 공용 인터페이스/타입
- `download_attachments(...)` : 공급자 무관 저장 유틸

신규 공급자 추가 시:
1. `MailProvider`를 구현한 모듈 추가 (예: `graph_provider.py`).
2. `get_provider`의 매핑에 `provider_id` 추가.
"""

from __future__ import annotations

from app.core.mail.base import FetchResult, MailAttachment, MailProvider
from app.core.mail.gmail_provider import GmailMailProvider
from app.core.mail.graph_provider import GraphMailProvider
from app.core.mail.imap_provider import ImapMailProvider
from app.core.mail.mapi_provider import MapiMailProvider
from app.models.profile import MailConfig


_PROVIDERS: dict[str, type[MailProvider]] = {
    "imap": ImapMailProvider,
    "graph": GraphMailProvider,
    "mapi": MapiMailProvider,
    "gmail": GmailMailProvider,
}


def get_provider(mail_config: MailConfig) -> MailProvider:
    """MailConfig.provider 값에 맞는 공급자 인스턴스를 반환한다."""
    provider_id = (mail_config.provider or "imap").lower()
    cls = _PROVIDERS.get(provider_id)
    if cls is None:
        raise ValueError(f"지원하지 않는 메일 공급자: {provider_id}")
    return cls(mail_config)


def download_attachments(
    attachments: list[MailAttachment],
    download_folder: str,
    use_filename_template: bool = True,
    filename_template: str = "{date}_{subject}_{original}",
) -> list[str]:
    """첨부파일을 다운로드 폴더에 저장한다 (공급자 무관)."""
    from app.utils.file_utils import generate_pdf_filename, save_pdf

    saved_paths: list[str] = []
    for att in attachments:
        filename = generate_pdf_filename(
            subject=att.subject,
            original_filename=att.filename,
            date=att.date,
            template=filename_template if use_filename_template else "{original}",
        )
        filepath = save_pdf(att.data, download_folder, filename)
        saved_paths.append(filepath)
    return saved_paths


__all__ = [
    "FetchResult",
    "GmailMailProvider",
    "GraphMailProvider",
    "ImapMailProvider",
    "MailAttachment",
    "MailProvider",
    "MapiMailProvider",
    "download_attachments",
    "get_provider",
]
