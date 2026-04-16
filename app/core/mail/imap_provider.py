"""
MPSEP IMAP Mail Provider — IMAP 공급자 구현

기존 `app/core/mail_fetcher.py`의 IMAP 로직을 그대로 이관한 모듈.
공개 API 회귀를 막기 위해 내부 헬퍼(`_build_search_criteria`, `_parse_time` 등)와
`test_connection_plain`은 기존 이름을 유지한다.
"""

from __future__ import annotations

import email
import fnmatch
import imaplib
from datetime import date, datetime, time, timedelta
from email.header import decode_header
from email.utils import parsedate_to_datetime

from app.core.mail.base import FetchResult, MailAttachment, MailProvider
from app.models.profile import FilterConfig, MailConfig
from app.utils.logger import get_logger

logger = get_logger("MPSEP.mail.imap")

IMAP_TIMEOUT = 30  # 초


def _connect_imap(
    server: str, port: int, use_ssl: bool = True,
) -> imaplib.IMAP4:
    """IMAP 연결을 생성합니다. 호출자가 반드시 logout()을 보장해야 합니다."""
    if use_ssl:
        return imaplib.IMAP4_SSL(server, port, timeout=IMAP_TIMEOUT)
    return imaplib.IMAP4(server, port, timeout=IMAP_TIMEOUT)


def _format_imap_error(exc: Exception, server: str, port: int) -> str:
    """IMAP 예외를 사용자 친화적 메시지로 변환합니다."""
    if isinstance(exc, imaplib.IMAP4.error):
        return f"IMAP 인증 실패: {exc}"
    if isinstance(exc, ConnectionRefusedError):
        return f"서버 연결 거부: {server}:{port}"
    if isinstance(exc, TimeoutError):
        return f"서버 연결 시간 초과: {server}"
    return f"연결 실패: {type(exc).__name__}: {exc}"


def _decode_mime_header(header_value: str) -> str:
    """MIME 인코딩된 헤더를 디코드"""
    if not header_value:
        return ""
    decoded_parts = decode_header(header_value)
    result = []
    for part, charset in decoded_parts:
        if isinstance(part, bytes):
            result.append(part.decode(charset or "utf-8", errors="replace"))
        else:
            result.append(part)
    return " ".join(result)


def _parse_time(time_str: str) -> time:
    """'HH:MM' 형식 문자열을 time 객체로 변환"""
    parts = time_str.split(":")
    return time(int(parts[0]), int(parts[1]))


def _extract_fetch_bytes(fetch_data: object) -> bytes | None:
    """imaplib fetch 응답에서 실제 바이트 payload를 추출"""
    if not isinstance(fetch_data, list):
        return None

    for part in fetch_data:
        if isinstance(part, tuple) and len(part) >= 2 and isinstance(part[1], (bytes, bytearray)):
            return bytes(part[1])
    return None


def _parse_message_datetime(date_header: str) -> datetime:
    """메일 Date 헤더를 datetime으로 파싱하고 실패 시 현재 시간 반환"""
    try:
        return parsedate_to_datetime(date_header)
    except (ValueError, TypeError):
        return datetime.now()


def _parse_specific_date(value: str) -> date | None:
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return None


def _resolve_date_window(filter_config: FilterConfig) -> tuple[date, date]:
    """검색 대상 날짜 범위 [start, end)를 반환."""
    today = datetime.now().date()
    mode = (filter_config.date_mode or "today").lower()
    if mode == "yesterday":
        start = today - timedelta(days=1)
        return start, today
    if mode == "specific":
        selected = _parse_specific_date(filter_config.specific_date)
        if selected:
            return selected, selected + timedelta(days=1)
        return today, today + timedelta(days=1)
    if mode == "range":
        start = _parse_specific_date(filter_config.range_start_date)
        end = _parse_specific_date(filter_config.range_end_date)
        if start and end:
            if end < start:
                start, end = end, start
            return start, end + timedelta(days=1)
        if start:
            return start, start + timedelta(days=1)
        if end:
            return end, end + timedelta(days=1)
        return today, today + timedelta(days=1)
    return today, today + timedelta(days=1)


def _build_search_criteria(filter_config: FilterConfig) -> str:
    """IMAP SEARCH 명령어 조건 구성"""
    criteria_parts = []

    # 날짜 범위 조건
    start_date, end_date = _resolve_date_window(filter_config)
    criteria_parts.append(f'SINCE "{start_date.strftime("%d-%b-%Y")}"')
    criteria_parts.append(f'BEFORE "{end_date.strftime("%d-%b-%Y")}"')

    # 발신자 필터
    if filter_config.from_address:
        criteria_parts.append(f'FROM "{filter_config.from_address}"')

    # 제목 키워드는 클라이언트 측에서 필터링한다.
    # IMAP SEARCH SUBJECT는 서버/라이브러리 조합에 따라 비ASCII(한글)에서 인코딩 오류가 발생할 수 있다.
    # 따라서 서버 검색에서는 제외하고, fetch 후 _decode_mime_header + contains 검사로 처리한다.

    if len(criteria_parts) == 0:
        return "ALL"
    elif len(criteria_parts) == 1:
        return criteria_parts[0]
    else:
        return " ".join(criteria_parts)


def test_connection_plain(
    server: str,
    port: int,
    username: str,
    password: str,
    use_ssl: bool = True,
) -> tuple[bool, str]:
    """
    평문 비밀번호로 IMAP 연결 테스트 (설정 화면에서 암호화 전 테스트용).
    """
    conn = None
    try:
        conn = _connect_imap(server, port, use_ssl)
        conn.login(username, password)
        conn.select("INBOX")

        logger.info(f"IMAP 연결 테스트 성공: {server}")
        return True, "연결 성공!"
    except Exception as exc:
        msg = _format_imap_error(exc, server, port)
        logger.error(msg)
        return False, msg
    finally:
        if conn:
            try:
                conn.logout()
            except Exception:
                pass


class ImapMailProvider(MailProvider):
    """IMAP (SSL/TLS) 기반 메일 공급자."""

    provider_id = "imap"

    def test_connection(self) -> tuple[bool, str]:
        from app.utils.crypto import decrypt_password

        password = decrypt_password(self.config.encrypted_password)
        return test_connection_plain(
            server=self.config.server,
            port=self.config.port,
            username=self.config.username,
            password=password,
            use_ssl=self.config.use_ssl,
        )

    def fetch_pdf_attachments(
        self,
        filter_config: FilterConfig,
        processed_ids: set[str] | None = None,
        ignore_time_filter: bool = False,
    ) -> FetchResult:
        result = FetchResult()
        if processed_ids is None:
            processed_ids = set()

        mail_config = self.config

        conn = None
        try:
            conn = _connect_imap(mail_config.server, mail_config.port, mail_config.use_ssl)
            from app.utils.crypto import decrypt_password
            password = decrypt_password(mail_config.encrypted_password)
            conn.login(mail_config.username, password)
            conn.select("INBOX")

            search_criteria = _build_search_criteria(filter_config)
            logger.info(f"IMAP 검색: {search_criteria}")

            status, data = conn.search(None, search_criteria)
            if status != "OK":
                result.errors.append("IMAP 검색 실패")
                return result

            msg_ids = data[0].split()
            result.total_mails_checked = len(msg_ids)
            logger.info(f"검색된 메일 수: {len(msg_ids)}")

            start_date, end_date = _resolve_date_window(filter_config)

            apply_time_filter = (not ignore_time_filter) and (not filter_config.full_day)
            if apply_time_filter:
                time_start = _parse_time(filter_config.time_start)
                time_end = _parse_time(filter_config.time_end)

            for msg_id in msg_ids:
                try:
                    # 1) 헤더만 먼저 가져와 값싼 필터(중복/발신자/제목/시간)로 선별
                    status, header_data = conn.fetch(
                        msg_id,
                        "(BODY.PEEK[HEADER.FIELDS (MESSAGE-ID FROM SUBJECT DATE)])",
                    )
                    if status != "OK":
                        continue

                    raw_header = _extract_fetch_bytes(header_data)
                    if not raw_header:
                        continue

                    header_msg = email.message_from_bytes(raw_header)

                    # Message-ID 중복 체크
                    message_id = header_msg.get("Message-ID", "")
                    if message_id in processed_ids:
                        logger.debug(f"이미 처리됨, 건너뜀: {message_id}")
                        continue

                    # 발신자 필터
                    sender = _decode_mime_header(header_msg.get("From", ""))
                    if filter_config.from_address:
                        if filter_config.from_address.lower() not in sender.lower():
                            continue

                    # 제목 필터
                    subject = _decode_mime_header(header_msg.get("Subject", ""))
                    if filter_config.subject_keywords:
                        if not any(kw.lower() in subject.lower()
                                   for kw in filter_config.subject_keywords):
                            continue

                    # 날짜 필터
                    msg_datetime = _parse_message_datetime(header_msg.get("Date", ""))
                    msg_date = msg_datetime.date()
                    if not (start_date <= msg_date < end_date):
                        continue

                    # 시간 필터
                    if apply_time_filter:
                        msg_time = msg_datetime.time()
                        if not (time_start <= msg_time <= time_end):
                            continue

                    # 2) 선필터 통과한 메일만 본문 전체를 가져와 첨부파일 파싱
                    status, msg_data = conn.fetch(msg_id, "(RFC822)")
                    if status != "OK":
                        continue
                    raw_email = _extract_fetch_bytes(msg_data)
                    if not raw_email:
                        continue
                    msg = email.message_from_bytes(raw_email)

                    for part in msg.walk():
                        if part.get_content_maintype() == "multipart":
                            continue

                        filename = part.get_filename()
                        if not filename:
                            continue

                        filename = _decode_mime_header(filename)

                        if filter_config.attachment_pattern:
                            if not fnmatch.fnmatch(
                                filename.lower(),
                                filter_config.attachment_pattern.lower(),
                            ):
                                continue

                        if not filename.lower().endswith(".pdf"):
                            continue

                        payload = part.get_payload(decode=True)
                        if payload:
                            attachment = MailAttachment(
                                message_id=message_id,
                                subject=subject,
                                sender=sender,
                                date=msg_datetime,
                                filename=filename,
                                data=payload,
                            )
                            result.attachments.append(attachment)
                            logger.info(
                                f"PDF 발견: {filename} "
                                f"({len(payload):,} bytes) from '{subject}'"
                            )

                except Exception as e:
                    error_msg = f"메일 처리 중 오류: {e}"
                    logger.error(error_msg)
                    result.errors.append(error_msg)

            logger.info(
                f"검색 완료: {len(result.attachments)}개 PDF, "
                f"{len(result.errors)}개 오류"
            )

        except Exception as e:
            error_msg = f"IMAP 연결/검색 실패: {e}"
            logger.error(error_msg)
            result.errors.append(error_msg)
        finally:
            if conn:
                try:
                    conn.logout()
                except Exception:
                    pass

        return result
