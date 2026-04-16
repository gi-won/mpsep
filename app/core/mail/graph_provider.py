"""
MPSEP Microsoft Graph Mail Provider — Outlook 365 / Exchange Online

OAuth2 Device Code flow(MSAL Public Client) 기반 읽기 전용 메일 연동.

UI(OAuth 다이얼로그)는 다음 두 단계로 provider를 사용한다:
1. `begin_device_login()` — 즉시 반환, 사용자에게 표시할 코드/URL을 받는다.
2. `complete_device_login(flow)` — 사용자가 입력을 끝낼 때까지 블로킹. 반드시 워커 스레드에서 호출.

토큰 캐시는 MSAL `SerializableTokenCache`를 직렬화한 뒤 DPAPI-Fernet로 암호화해
`MailConfig.oauth_token_cache_enc`에 저장한다.
"""

from __future__ import annotations

import base64
import fnmatch
import json
import os
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Optional

from app.core.mail.base import FetchResult, MailAttachment, MailProvider
from app.models.profile import FilterConfig, MailConfig
from app.utils.logger import get_logger

logger = get_logger("MPSEP.mail.graph")

# 최소 스코프: 읽기 전용 메일. offline_access는 MSAL이 자동으로 추가.
GRAPH_SCOPES = ["Mail.Read"]

# 배포 빌드에서 Cellestasoft가 등록한 MPSEP Azure AD 앱의 client_id.
# Phase B 릴리스 시점에 실제 값 주입. 개발/테스트는 `MailConfig.oauth_client_id` 또는
# `MPSEP_GRAPH_CLIENT_ID` 환경변수로 오버라이드한다.
DEFAULT_GRAPH_CLIENT_ID = ""

GRAPH_BASE = "https://graph.microsoft.com/v1.0"
HTTP_TIMEOUT = 30


def _resolve_client_id(mail_config: MailConfig) -> str:
    return (
        (mail_config.oauth_client_id or "").strip()
        or os.environ.get("MPSEP_GRAPH_CLIENT_ID", "").strip()
        or DEFAULT_GRAPH_CLIENT_ID
    )


def _resolve_authority(mail_config: MailConfig) -> str:
    tenant = (mail_config.oauth_tenant or "common").strip() or "common"
    return f"https://login.microsoftonline.com/{tenant}"


class GraphMailProvider(MailProvider):
    """Microsoft Graph 기반 메일 공급자."""

    provider_id = "graph"

    def __init__(self, mail_config: MailConfig):
        super().__init__(mail_config)
        self._app = None  # msal.PublicClientApplication
        self._cache = None  # msal.SerializableTokenCache

    # ------------------------------------------------------------------
    # MSAL 앱 / 토큰 캐시
    # ------------------------------------------------------------------

    def _build_app(self):
        """MSAL PublicClientApplication을 준비한다 (msal 미설치 시 RuntimeError)."""
        try:
            from msal import PublicClientApplication, SerializableTokenCache
        except ImportError as exc:
            raise RuntimeError(
                "msal 패키지가 설치되지 않았습니다. `pip install msal` 후 재시도하세요."
            ) from exc

        client_id = _resolve_client_id(self.config)
        if not client_id:
            raise RuntimeError(
                "Microsoft Graph client_id가 설정되지 않았습니다. "
                "`MPSEP_GRAPH_CLIENT_ID` 환경변수 또는 프로필 설정에서 지정하세요."
            )

        cache = SerializableTokenCache()
        if self.config.oauth_token_cache_enc:
            try:
                from app.utils.crypto import decrypt_password

                cache.deserialize(decrypt_password(self.config.oauth_token_cache_enc))
            except Exception as exc:
                logger.warning("토큰 캐시 복호화 실패 — 재로그인 필요: %s", exc)

        self._cache = cache
        self._app = PublicClientApplication(
            client_id=client_id,
            authority=_resolve_authority(self.config),
            token_cache=cache,
        )
        return self._app

    def _persist_cache_if_changed(self) -> None:
        if self._cache is None or not self._cache.has_state_changed:
            return
        try:
            from app.utils.crypto import encrypt_password

            self.config.oauth_token_cache_enc = encrypt_password(self._cache.serialize())
        except Exception as exc:
            logger.error("토큰 캐시 저장 실패: %s", exc)

    # ------------------------------------------------------------------
    # Device Code 로그인 / 로그아웃
    # ------------------------------------------------------------------

    def begin_device_login(self) -> dict:
        """Device flow를 시작하고 사용자에게 보여줄 코드/URL dict를 반환한다."""
        app = self._build_app()
        flow = app.initiate_device_flow(scopes=GRAPH_SCOPES)
        if "user_code" not in flow:
            raise RuntimeError(f"Device flow 초기화 실패: {flow.get('error_description') or flow}")
        return flow

    def complete_device_login(self, flow: dict) -> tuple[bool, str]:
        """사용자 완료를 대기한다. 블로킹 — UI 스레드에서 직접 호출 금지."""
        if self._app is None:
            raise RuntimeError("begin_device_login이 선행되지 않았습니다.")
        result = self._app.acquire_token_by_device_flow(flow)
        if "access_token" not in result:
            msg = result.get("error_description") or result.get("error") or str(result)
            return False, f"Microsoft 로그인 실패: {msg}"
        claims = result.get("id_token_claims", {}) or {}
        account = (
            claims.get("preferred_username")
            or claims.get("email")
            or ""
        )
        self.config.oauth_account = account
        self._persist_cache_if_changed()
        return True, f"로그인 완료 ({account})" if account else "로그인 완료"

    def logout(self) -> None:
        """저장된 토큰 캐시와 계정 정보를 제거한다."""
        self.config.oauth_token_cache_enc = ""
        self.config.oauth_account = ""
        self._app = None
        self._cache = None

    # ------------------------------------------------------------------
    # Access token 획득
    # ------------------------------------------------------------------

    def _acquire_token(self) -> str:
        app = self._build_app()
        accounts = app.get_accounts(username=self.config.oauth_account or None)
        if not accounts:
            raise RuntimeError("Microsoft 로그인이 필요합니다. 프로필의 메일 연결에서 로그인하세요.")
        result = app.acquire_token_silent(GRAPH_SCOPES, account=accounts[0])
        if not result or "access_token" not in result:
            raise RuntimeError("Microsoft 액세스 토큰 갱신 실패 — 재로그인이 필요합니다.")
        self._persist_cache_if_changed()
        return result["access_token"]

    # ------------------------------------------------------------------
    # MailProvider API
    # ------------------------------------------------------------------

    def test_connection(self) -> tuple[bool, str]:
        try:
            token = self._acquire_token()
        except Exception as exc:
            return False, str(exc)
        try:
            data = self._graph_get(token, "/me")
            email = data.get("userPrincipalName") or data.get("mail") or ""
            return True, f"연결 성공! ({email})" if email else "연결 성공!"
        except Exception as exc:
            return False, f"Graph /me 호출 실패: {exc}"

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
            token = self._acquire_token()
        except Exception as exc:
            result.errors.append(str(exc))
            return result

        from app.core.mail.imap_provider import _parse_time, _resolve_date_window

        start_date, end_date = _resolve_date_window(filter_config)
        start_iso = f"{start_date.isoformat()}T00:00:00Z"
        end_iso = f"{end_date.isoformat()}T00:00:00Z"

        filter_parts = [
            "hasAttachments eq true",
            f"receivedDateTime ge {start_iso}",
            f"receivedDateTime lt {end_iso}",
        ]
        if filter_config.from_address:
            safe = filter_config.from_address.replace("'", "''")
            filter_parts.append(f"from/emailAddress/address eq '{safe}'")
        filter_query = " and ".join(filter_parts)

        apply_time_filter = (not ignore_time_filter) and (not filter_config.full_day)
        time_start = time_end = None
        if apply_time_filter:
            time_start = _parse_time(filter_config.time_start)
            time_end = _parse_time(filter_config.time_end)

        params = {
            "$filter": filter_query,
            "$select": "id,subject,from,receivedDateTime,hasAttachments",
            "$top": "50",
            "$orderby": "receivedDateTime desc",
        }

        try:
            listing = self._graph_get(token, "/me/messages", params=params)
        except Exception as exc:
            result.errors.append(f"Graph 메일 검색 실패: {exc}")
            return result

        messages = listing.get("value", [])
        result.total_mails_checked = len(messages)

        for msg in messages:
            try:
                message_id = msg.get("id", "") or ""
                if not message_id or message_id in processed_ids:
                    continue

                subject = msg.get("subject", "") or ""
                if filter_config.subject_keywords:
                    if not any(kw.lower() in subject.lower() for kw in filter_config.subject_keywords):
                        continue

                sender_wrapper = (msg.get("from") or {}).get("emailAddress") or {}
                sender = sender_wrapper.get("address", "") or ""

                received_str = msg.get("receivedDateTime", "")
                try:
                    msg_datetime = datetime.fromisoformat(received_str.replace("Z", "+00:00"))
                except Exception:
                    msg_datetime = datetime.now(timezone.utc)

                if apply_time_filter and time_start is not None and time_end is not None:
                    msg_time = msg_datetime.time().replace(tzinfo=None)
                    if not (time_start <= msg_time <= time_end):
                        continue

                attachments_listing = self._graph_get(
                    token,
                    f"/me/messages/{message_id}/attachments",
                    params={"$select": "id,name,contentType,size"},
                )
                for att in attachments_listing.get("value", []):
                    name = att.get("name", "") or ""
                    if filter_config.attachment_pattern and not fnmatch.fnmatch(
                        name.lower(), filter_config.attachment_pattern.lower(),
                    ):
                        continue
                    if not name.lower().endswith(".pdf"):
                        continue

                    att_id = att.get("id", "")
                    full = self._graph_get(
                        token,
                        f"/me/messages/{message_id}/attachments/{att_id}",
                    )
                    b64 = full.get("contentBytes", "")
                    if not b64:
                        continue
                    try:
                        data = base64.b64decode(b64)
                    except Exception as exc:
                        result.errors.append(f"첨부 디코드 실패({name}): {exc}")
                        continue
                    result.attachments.append(MailAttachment(
                        message_id=message_id,
                        subject=subject,
                        sender=sender,
                        date=msg_datetime,
                        filename=name,
                        data=data,
                    ))
                    logger.info(
                        "Graph PDF 발견: %s (%d bytes) from '%s'",
                        name, len(data), subject,
                    )
            except Exception as exc:
                err = f"Graph 메시지 처리 실패: {exc}"
                logger.error(err)
                result.errors.append(err)

        logger.info("Graph 검색 완료: %d PDF, %d 오류", len(result.attachments), len(result.errors))
        return result

    # ------------------------------------------------------------------
    # HTTP 헬퍼
    # ------------------------------------------------------------------

    def _graph_get(self, token: str, path: str, params: Optional[dict] = None) -> dict:
        url = f"{GRAPH_BASE}{path}"
        if params:
            url += "?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(
            url,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
            },
        )
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
            body = resp.read()
        return json.loads(body.decode("utf-8"))
