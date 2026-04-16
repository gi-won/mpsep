"""
MPSEP Gmail Mail Provider — Google Workspace / Gmail (Phase D)

OAuth2 loopback (Desktop app) flow. 외부 SDK(google-api-python-client)에 의존하지 않고
표준 라이브러리(`urllib`, `http.server`)로 토큰 교환과 API 호출을 수행한다.

흐름:
1. `begin_loopback_login()` — 임의 포트의 로컬 HTTP 서버를 띄우고 `accounts.google.com`
   인증 URL을 만들어 반환 + 브라우저 오픈.
2. `complete_loopback_login(context, timeout)` — 워커 스레드에서 사용자가 브라우저
   동의를 끝낼 때까지 블로킹하며 code → token 교환을 수행.

토큰 캐시는 JSON(`{client_id, client_secret, token_uri, refresh_token, expiry}`)을
DPAPI-Fernet로 암호화해 `MailConfig.oauth_token_cache_enc`에 저장한다. Access token은
메모리에만 유지하고 필요 시 `refresh_token`으로 갱신한다.
"""

from __future__ import annotations

import base64
import fnmatch
import json
import os
import socket
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Optional

from app.core.mail.base import FetchResult, MailAttachment, MailProvider
from app.models.profile import FilterConfig, MailConfig
from app.utils.logger import get_logger

logger = get_logger("MPSEP.mail.gmail")

GMAIL_SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]
AUTH_URI = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URI = "https://oauth2.googleapis.com/token"
GMAIL_BASE = "https://gmail.googleapis.com/gmail/v1"

# 배포 빌드에서 Cellestasoft가 등록한 MPSEP OAuth 클라이언트 값.
# Phase D 릴리스 시점에 실제 값 주입.
DEFAULT_GMAIL_CLIENT_ID = ""
DEFAULT_GMAIL_CLIENT_SECRET = ""

HTTP_TIMEOUT = 30
LOGIN_TIMEOUT_SECONDS = 300


def _resolve_client_id(mail_config: MailConfig) -> str:
    return (
        (mail_config.oauth_client_id or "").strip()
        or os.environ.get("MPSEP_GMAIL_CLIENT_ID", "").strip()
        or DEFAULT_GMAIL_CLIENT_ID
    )


def _resolve_client_secret(mail_config: MailConfig) -> str:
    return (
        (mail_config.oauth_client_secret or "").strip()
        or os.environ.get("MPSEP_GMAIL_CLIENT_SECRET", "").strip()
        or DEFAULT_GMAIL_CLIENT_SECRET
    )


# ------------------------------------------------------------------
# Loopback HTTP 서버 (code 수신)
# ------------------------------------------------------------------


class _LoopbackState:
    def __init__(self) -> None:
        self.code: Optional[str] = None
        self.error: Optional[str] = None
        self.done = threading.Event()


class _LoopbackHandler(BaseHTTPRequestHandler):
    state: _LoopbackState  # 클래스 변수로 주입

    def do_GET(self) -> None:  # noqa: N802 (BaseHTTPRequestHandler API)
        parsed = urllib.parse.urlparse(self.path)
        params = urllib.parse.parse_qs(parsed.query)
        code = params.get("code", [None])[0]
        error = params.get("error", [None])[0]
        if code:
            self.state.code = code
            body = b"<html><body><h2>MPSEP - Google \xeb\xa1\x9c\xea\xb7\xb8\xec\x9d\xb8 \xec\x99\x84\xeb\xa3\x8c</h2><p>\xec\xb0\xbd\xec\x9d\x84 \xeb\x8b\xab\xea\xb3\xa0 MPSEP\xec\x9c\xbc\xeb\xa1\x9c \xeb\x8f\x8c\xec\x95\x84\xea\xb0\x80\xec\x84\xb8\xec\x9a\x94.</p></body></html>"
            self.send_response(200)
        else:
            self.state.error = error or "no_code"
            body = b"<html><body><h2>MPSEP - Google \xeb\xa1\x9c\xea\xb7\xb8\xec\x9d\xb8 \xec\x8b\xa4\xed\x8c\xa8</h2></body></html>"
            self.send_response(400)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        self.state.done.set()

    def log_message(self, *_args) -> None:  # 콘솔 로그 억제
        return


def _pick_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class GmailMailProvider(MailProvider):
    """Gmail API 기반 메일 공급자."""

    provider_id = "gmail"

    def __init__(self, mail_config: MailConfig):
        super().__init__(mail_config)
        self._access_token: Optional[str] = None
        self._access_token_expiry: float = 0.0

    # ------------------------------------------------------------------
    # 로그인 (loopback)
    # ------------------------------------------------------------------

    def begin_loopback_login(self) -> dict:
        """로컬 HTTP 서버를 띄우고 Google 동의 화면을 브라우저로 연다.

        반환 dict는 `complete_loopback_login`에 그대로 전달한다.
        """
        client_id = _resolve_client_id(self.config)
        client_secret = _resolve_client_secret(self.config)
        if not client_id or not client_secret:
            raise RuntimeError(
                "Gmail OAuth client_id/secret이 설정되지 않았습니다. "
                "`MPSEP_GMAIL_CLIENT_ID` / `MPSEP_GMAIL_CLIENT_SECRET` 환경변수 또는 프로필 설정을 확인하세요."
            )

        port = _pick_free_port()
        redirect_uri = f"http://127.0.0.1:{port}/"
        state = _LoopbackState()

        # Handler에 state를 주입해 클로저 대신 서브클래스로 전달.
        handler_cls = type(
            "_BoundLoopbackHandler",
            (_LoopbackHandler,),
            {"state": state},
        )
        server = HTTPServer(("127.0.0.1", port), handler_cls)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        auth_params = {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": " ".join(GMAIL_SCOPES),
            "access_type": "offline",
            "prompt": "consent",  # refresh_token을 반드시 받기 위해
        }
        auth_url = f"{AUTH_URI}?{urllib.parse.urlencode(auth_params)}"

        webbrowser.open(auth_url)
        logger.info("Gmail 로그인 대기 중 (loopback port %d)", port)
        return {
            "server": server,
            "state": state,
            "redirect_uri": redirect_uri,
            "client_id": client_id,
            "client_secret": client_secret,
            "auth_url": auth_url,
        }

    def complete_loopback_login(
        self, context: dict, timeout: int = LOGIN_TIMEOUT_SECONDS,
    ) -> tuple[bool, str]:
        """사용자 동의를 대기하고 code → token 교환 + 캐시 저장."""
        server: HTTPServer = context["server"]
        state: _LoopbackState = context["state"]
        redirect_uri: str = context["redirect_uri"]
        client_id: str = context["client_id"]
        client_secret: str = context["client_secret"]

        try:
            finished = state.done.wait(timeout=timeout)
            if not finished:
                return False, "Google 로그인 시간 초과 (5분)."
            if not state.code:
                return False, f"Google 로그인 실패: {state.error or 'unknown'}"

            token_payload = urllib.parse.urlencode({
                "code": state.code,
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            }).encode("utf-8")
            req = urllib.request.Request(
                TOKEN_URI,
                data=token_payload,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
                tokens = json.loads(resp.read().decode("utf-8"))

            access_token = tokens.get("access_token", "")
            refresh_token = tokens.get("refresh_token", "")
            if not access_token or not refresh_token:
                return False, f"Google 토큰 응답에 access/refresh token 누락: {tokens}"

            # 사용자 이메일 조회(프로필)
            email = self._fetch_gmail_email(access_token)

            self._access_token = access_token
            self._access_token_expiry = time.time() + float(tokens.get("expires_in", 3600)) - 60
            self.config.oauth_account = email
            self._persist_tokens(
                refresh_token=refresh_token,
                client_id=client_id,
                client_secret=client_secret,
            )
            return True, f"로그인 완료 ({email})" if email else "로그인 완료"
        except Exception as exc:
            return False, f"Google 로그인 실패: {exc}"
        finally:
            try:
                server.shutdown()
                server.server_close()
            except Exception:
                pass

    # ------------------------------------------------------------------
    # 로그아웃
    # ------------------------------------------------------------------

    def logout(self) -> None:
        self.config.oauth_account = ""
        self.config.oauth_token_cache_enc = ""
        self._access_token = None
        self._access_token_expiry = 0.0

    # ------------------------------------------------------------------
    # 토큰 캐시 / 갱신
    # ------------------------------------------------------------------

    def _persist_tokens(
        self, refresh_token: str, client_id: str, client_secret: str,
    ) -> None:
        try:
            from app.utils.crypto import encrypt_password

            cache = {
                "refresh_token": refresh_token,
                "client_id": client_id,
                "client_secret": client_secret,
                "token_uri": TOKEN_URI,
            }
            self.config.oauth_token_cache_enc = encrypt_password(json.dumps(cache))
        except Exception as exc:
            logger.error("Gmail 토큰 캐시 저장 실패: %s", exc)

    def _load_tokens(self) -> dict:
        if not self.config.oauth_token_cache_enc:
            raise RuntimeError("Google 로그인이 필요합니다. 프로필의 메일 연결에서 로그인하세요.")
        from app.utils.crypto import decrypt_password

        raw = decrypt_password(self.config.oauth_token_cache_enc)
        return json.loads(raw)

    def _acquire_token(self) -> str:
        if self._access_token and time.time() < self._access_token_expiry:
            return self._access_token
        cache = self._load_tokens()
        payload = urllib.parse.urlencode({
            "client_id": cache["client_id"],
            "client_secret": cache["client_secret"],
            "refresh_token": cache["refresh_token"],
            "grant_type": "refresh_token",
        }).encode("utf-8")
        req = urllib.request.Request(
            cache.get("token_uri", TOKEN_URI),
            data=payload,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
            tokens = json.loads(resp.read().decode("utf-8"))
        access = tokens.get("access_token")
        if not access:
            raise RuntimeError(f"Google 토큰 갱신 실패: {tokens}")
        self._access_token = access
        self._access_token_expiry = time.time() + float(tokens.get("expires_in", 3600)) - 60
        return access

    # ------------------------------------------------------------------
    # MailProvider API
    # ------------------------------------------------------------------

    def test_connection(self) -> tuple[bool, str]:
        try:
            token = self._acquire_token()
            email = self._fetch_gmail_email(token)
            return True, f"연결 성공! ({email})" if email else "연결 성공!"
        except Exception as exc:
            return False, f"Gmail 연결 실패: {exc}"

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
        query_parts = [
            "has:attachment",
            "filename:pdf",
            f"after:{start_date.strftime('%Y/%m/%d')}",
            f"before:{end_date.strftime('%Y/%m/%d')}",
        ]
        if filter_config.from_address:
            query_parts.append(f"from:{filter_config.from_address}")
        if filter_config.subject_keywords:
            # Gmail: subject:(foo OR bar)
            kws = " OR ".join(f'"{kw}"' for kw in filter_config.subject_keywords)
            query_parts.append(f"subject:({kws})")
        query = " ".join(query_parts)

        apply_time_filter = (not ignore_time_filter) and (not filter_config.full_day)
        time_start = time_end = None
        if apply_time_filter:
            time_start = _parse_time(filter_config.time_start)
            time_end = _parse_time(filter_config.time_end)

        try:
            listing = self._gmail_get(
                token, "/users/me/messages",
                params={"q": query, "maxResults": "50"},
            )
        except Exception as exc:
            result.errors.append(f"Gmail 메일 검색 실패: {exc}")
            return result

        messages = listing.get("messages", []) or []
        result.total_mails_checked = len(messages)

        for msg_ref in messages:
            try:
                msg_id = msg_ref.get("id", "") or ""
                if not msg_id or msg_id in processed_ids:
                    continue

                msg = self._gmail_get(
                    token, f"/users/me/messages/{msg_id}",
                    params={"format": "full"},
                )
                headers = {
                    h.get("name", "").lower(): h.get("value", "") or ""
                    for h in (msg.get("payload", {}).get("headers", []) or [])
                }
                subject = headers.get("subject", "") or ""
                sender = headers.get("from", "") or ""
                internal_ms = int(msg.get("internalDate", "0") or 0)
                msg_datetime = (
                    datetime.fromtimestamp(internal_ms / 1000.0, tz=timezone.utc)
                    if internal_ms
                    else datetime.now(timezone.utc)
                )

                if apply_time_filter and time_start is not None and time_end is not None:
                    msg_time = msg_datetime.astimezone().time().replace(tzinfo=None, microsecond=0)
                    if not (time_start <= msg_time <= time_end):
                        continue

                for part in _walk_parts(msg.get("payload", {})):
                    filename = part.get("filename", "") or ""
                    if not filename:
                        continue
                    if filter_config.attachment_pattern and not fnmatch.fnmatch(
                        filename.lower(), filter_config.attachment_pattern.lower(),
                    ):
                        continue
                    if not filename.lower().endswith(".pdf"):
                        continue
                    att_id = (part.get("body") or {}).get("attachmentId")
                    if not att_id:
                        continue
                    att = self._gmail_get(
                        token, f"/users/me/messages/{msg_id}/attachments/{att_id}",
                    )
                    b64 = att.get("data", "") or ""
                    if not b64:
                        continue
                    try:
                        data = base64.urlsafe_b64decode(b64 + "=" * (-len(b64) % 4))
                    except Exception as exc:
                        result.errors.append(f"첨부 디코드 실패({filename}): {exc}")
                        continue
                    result.attachments.append(MailAttachment(
                        message_id=msg_id,
                        subject=subject,
                        sender=sender,
                        date=msg_datetime,
                        filename=filename,
                        data=data,
                    ))
                    logger.info(
                        "Gmail PDF 발견: %s (%d bytes) from '%s'",
                        filename, len(data), subject,
                    )
            except Exception as exc:
                err = f"Gmail 메시지 처리 실패: {exc}"
                logger.error(err)
                result.errors.append(err)

        logger.info("Gmail 검색 완료: %d PDF, %d 오류", len(result.attachments), len(result.errors))
        return result

    # ------------------------------------------------------------------
    # HTTP 헬퍼
    # ------------------------------------------------------------------

    def _gmail_get(self, token: str, path: str, params: Optional[dict] = None) -> dict:
        url = f"{GMAIL_BASE}{path}"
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
            return json.loads(resp.read().decode("utf-8"))

    def _fetch_gmail_email(self, token: str) -> str:
        try:
            profile = self._gmail_get(token, "/users/me/profile")
            return profile.get("emailAddress", "") or ""
        except Exception:
            return ""


def _walk_parts(payload: dict):
    """Gmail message payload의 모든 파트를 재귀적으로 순회."""
    if not payload:
        return
    yield payload
    for child in payload.get("parts", []) or []:
        yield from _walk_parts(child)
