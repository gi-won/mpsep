"""
MPSEP Outlook Local (MAPI) Mail Provider — Phase C

pywin32를 통해 로컬에 설치된 Microsoft Outlook(클래식 Win32)에 MAPI로 붙어
지정된 스토어/폴더의 메일을 읽는다. 폐쇄망/Outlook 전용 단말에서 사용.

제약:
- Windows + Outlook(Classic) 설치 환경에서만 동작. pywin32는 지연 import.
- Attachment 바이트는 COM API가 직접 노출하지 않으므로 임시 파일에 `SaveAsFile` 후
  다시 읽어들인다.
- 폴더 경로 구분자는 `/` 또는 `\\` 둘 다 허용 (예: ``Inbox``, ``Inbox/영수증``).
"""

from __future__ import annotations

import fnmatch
import os
import tempfile
import uuid
from datetime import datetime, timedelta
from typing import Optional

from app.core.mail.base import FetchResult, MailAttachment, MailProvider
from app.models.profile import FilterConfig, MailConfig
from app.utils.logger import get_logger

logger = get_logger("MPSEP.mail.mapi")


def _import_win32():
    """pywin32의 `win32com.client` 모듈을 지연 import (Windows 전용)."""
    try:
        import pythoncom  # noqa: F401 — COM 초기화용
        import win32com.client  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "pywin32 패키지가 설치되지 않았습니다. `pip install pywin32` 후 재시도하세요."
        ) from exc
    return win32com.client


def _split_folder_path(path: str) -> list[str]:
    """폴더 경로를 세그먼트 리스트로 변환. 빈 경로면 'Inbox' 기본값."""
    norm = (path or "").replace("\\", "/").strip("/")
    if not norm:
        return ["Inbox"]
    return [seg for seg in norm.split("/") if seg]


def _resolve_store(namespace, store_name: str):
    """`mapi_store_name`과 일치하는 스토어를 찾는다 (빈 값이면 기본 스토어)."""
    stores = namespace.Stores
    if not store_name:
        return stores.Item(1)  # 1-based, 기본 스토어
    target = store_name.strip().lower()
    for idx in range(1, stores.Count + 1):
        store = stores.Item(idx)
        if (store.DisplayName or "").strip().lower() == target:
            return store
    raise RuntimeError(f"MAPI 스토어를 찾을 수 없습니다: {store_name}")


def _resolve_folder(store, folder_path: str):
    """스토어 루트에서 `folder_path` 세그먼트를 따라 내려간다."""
    segments = _split_folder_path(folder_path)

    # 첫 세그먼트가 'Inbox'면 기본 Inbox(olFolderInbox=6)를 사용, 외에는 루트에서 탐색.
    root = store.GetRootFolder()
    current = None
    if segments and segments[0].lower() == "inbox":
        try:
            current = store.GetDefaultFolder(6)  # olFolderInbox
            segments = segments[1:]
        except Exception:
            current = None
    if current is None:
        current = root

    for seg in segments:
        target = seg.strip().lower()
        found = None
        for idx in range(1, current.Folders.Count + 1):
            sub = current.Folders.Item(idx)
            if (sub.Name or "").strip().lower() == target:
                found = sub
                break
        if found is None:
            raise RuntimeError(f"MAPI 폴더를 찾을 수 없습니다: {folder_path}")
        current = found
    return current


def _format_outlook_datetime(dt: datetime) -> str:
    """Outlook Restrict 문법용 `MM/DD/YYYY HH:MM AM/PM` 문자열."""
    return dt.strftime("%m/%d/%Y %I:%M %p")


def _parse_outlook_datetime(value) -> datetime:
    """`ReceivedTime`이 pywintypes.datetime이거나 문자열인 경우 모두 수용."""
    try:
        return datetime(
            value.year, value.month, value.day,
            value.hour, value.minute, value.second,
        )
    except Exception:
        return datetime.now()


class MapiMailProvider(MailProvider):
    """로컬 Outlook(MAPI) 메일 공급자."""

    provider_id = "mapi"

    def __init__(self, mail_config: MailConfig):
        super().__init__(mail_config)
        self._namespace = None

    # ------------------------------------------------------------------
    # MAPI 네임스페이스 / 로그온
    # ------------------------------------------------------------------

    def _ensure_namespace(self):
        """Outlook 세션을 확보한다. 이미 떠 있으면 재사용."""
        if self._namespace is not None:
            return self._namespace
        client = _import_win32()
        app = client.Dispatch("Outlook.Application")
        namespace = app.GetNamespace("MAPI")
        profile = (self.config.mapi_profile_name or "").strip()
        try:
            namespace.Logon(profile, "", False, False)
        except Exception as exc:
            raise RuntimeError(f"Outlook MAPI 로그온 실패: {exc}") from exc
        self._namespace = namespace
        return namespace

    # ------------------------------------------------------------------
    # 공개 유틸 (UI용)
    # ------------------------------------------------------------------

    def list_stores(self) -> list[str]:
        """사용 가능한 스토어 이름 목록 (UI 콤보 채우기용)."""
        namespace = self._ensure_namespace()
        return [
            (namespace.Stores.Item(i).DisplayName or "")
            for i in range(1, namespace.Stores.Count + 1)
        ]

    # ------------------------------------------------------------------
    # MailProvider API
    # ------------------------------------------------------------------

    def test_connection(self) -> tuple[bool, str]:
        try:
            namespace = self._ensure_namespace()
            store = _resolve_store(namespace, self.config.mapi_store_name)
            folder = _resolve_folder(store, self.config.mapi_folder_path)
            count = folder.Items.Count
            store_label = store.DisplayName or "(기본 스토어)"
            return True, f"연결 성공! ({store_label} / {folder.Name}, {count}개 메일)"
        except Exception as exc:
            return False, f"Outlook MAPI 연결 실패: {exc}"

    def fetch_pdf_attachments(
        self,
        filter_config: FilterConfig,
        processed_ids: Optional[set[str]] = None,
        ignore_time_filter: bool = False,
    ) -> FetchResult:
        result = FetchResult()
        if processed_ids is None:
            processed_ids = set()

        try:
            namespace = self._ensure_namespace()
            store = _resolve_store(namespace, self.config.mapi_store_name)
            folder = _resolve_folder(store, self.config.mapi_folder_path)
        except Exception as exc:
            result.errors.append(str(exc))
            return result

        from app.core.mail.imap_provider import _parse_time, _resolve_date_window

        start_date, end_date = _resolve_date_window(filter_config)
        start_dt = datetime.combine(start_date, datetime.min.time())
        end_dt = datetime.combine(end_date, datetime.min.time())

        apply_time_filter = (not ignore_time_filter) and (not filter_config.full_day)
        time_start = time_end = None
        if apply_time_filter:
            time_start = _parse_time(filter_config.time_start)
            time_end = _parse_time(filter_config.time_end)

        restrict = (
            f"[ReceivedTime] >= '{_format_outlook_datetime(start_dt)}' "
            f"AND [ReceivedTime] < '{_format_outlook_datetime(end_dt)}'"
        )

        try:
            items = folder.Items
            items.Sort("[ReceivedTime]", True)
            filtered = items.Restrict(restrict)
        except Exception as exc:
            result.errors.append(f"MAPI 검색 실패: {exc}")
            return result

        count = filtered.Count
        result.total_mails_checked = count

        tmp_dir = tempfile.gettempdir()

        for idx in range(1, count + 1):
            try:
                item = filtered.Item(idx)
                # MailItem 이외(약속/작업 등)는 건너뜀 — Class=43이 olMail.
                item_class = getattr(item, "Class", 0)
                if item_class != 43:
                    continue

                entry_id = getattr(item, "EntryID", "") or ""
                if not entry_id or entry_id in processed_ids:
                    continue

                subject = getattr(item, "Subject", "") or ""
                if filter_config.subject_keywords:
                    if not any(kw.lower() in subject.lower() for kw in filter_config.subject_keywords):
                        continue

                sender = getattr(item, "SenderEmailAddress", "") or ""
                if filter_config.from_address:
                    if filter_config.from_address.lower() not in sender.lower():
                        continue

                msg_datetime = _parse_outlook_datetime(item.ReceivedTime)
                if apply_time_filter and time_start is not None and time_end is not None:
                    msg_time = msg_datetime.time().replace(microsecond=0)
                    if not (time_start <= msg_time <= time_end):
                        continue

                attachments = item.Attachments
                for a_idx in range(1, attachments.Count + 1):
                    att = attachments.Item(a_idx)
                    name = att.FileName or ""
                    if filter_config.attachment_pattern and not fnmatch.fnmatch(
                        name.lower(), filter_config.attachment_pattern.lower(),
                    ):
                        continue
                    if not name.lower().endswith(".pdf"):
                        continue

                    tmp_path = os.path.join(
                        tmp_dir, f"mpsep_mapi_{uuid.uuid4().hex}_{name}",
                    )
                    try:
                        att.SaveAsFile(tmp_path)
                        with open(tmp_path, "rb") as fp:
                            data = fp.read()
                    finally:
                        try:
                            os.remove(tmp_path)
                        except OSError:
                            pass

                    result.attachments.append(MailAttachment(
                        message_id=entry_id,
                        subject=subject,
                        sender=sender,
                        date=msg_datetime,
                        filename=name,
                        data=data,
                    ))
                    logger.info(
                        "MAPI PDF 발견: %s (%d bytes) from '%s'",
                        name, len(data), subject,
                    )
            except Exception as exc:
                err = f"MAPI 메시지 처리 실패: {exc}"
                logger.error(err)
                result.errors.append(err)

        logger.info("MAPI 검색 완료: %d PDF, %d 오류", len(result.attachments), len(result.errors))
        return result
