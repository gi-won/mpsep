"""
MPSEP Mail Providers — 공급자 추상화 계약 테스트 (v0.9.8 Phase A)

실 IMAP 서버에 접속하지 않는 단위 테스트만 포함한다. 실 접속이 필요한 시나리오는
Windows 로컬 수동 체크리스트(`deploy/home-server/mail-provider-e2e-checklist.md`,
Phase B 착수 시 작성 예정)로 이관한다.
"""

from __future__ import annotations

import unittest

from app.core.mail import get_provider
from app.core.mail.base import FetchResult, MailAttachment, MailProvider
from app.core.mail.gmail_provider import GmailMailProvider, _walk_parts
from app.core.mail.graph_provider import GraphMailProvider
from app.core.mail.imap_provider import ImapMailProvider
from app.core.mail.mapi_provider import (
    MapiMailProvider,
    _split_folder_path,
)
from app.models.profile import MailConfig


class MailProviderFactoryTests(unittest.TestCase):
    def test_default_provider_is_imap(self):
        config = MailConfig()
        provider = get_provider(config)
        self.assertIsInstance(provider, ImapMailProvider)
        self.assertEqual(provider.provider_id, "imap")

    def test_explicit_imap(self):
        config = MailConfig(provider="imap")
        self.assertIsInstance(get_provider(config), ImapMailProvider)

    def test_case_insensitive_provider_id(self):
        config = MailConfig(provider="IMAP")
        self.assertIsInstance(get_provider(config), ImapMailProvider)

    def test_unknown_provider_raises(self):
        config = MailConfig(provider="skype")
        with self.assertRaises(ValueError):
            get_provider(config)

    def test_graph_provider_selected(self):
        config = MailConfig(provider="graph")
        provider = get_provider(config)
        self.assertIsInstance(provider, GraphMailProvider)
        self.assertEqual(provider.provider_id, "graph")

    def test_mapi_provider_selected(self):
        config = MailConfig(provider="mapi")
        provider = get_provider(config)
        self.assertIsInstance(provider, MapiMailProvider)
        self.assertEqual(provider.provider_id, "mapi")

    def test_gmail_provider_selected(self):
        config = MailConfig(provider="gmail")
        provider = get_provider(config)
        self.assertIsInstance(provider, GmailMailProvider)
        self.assertEqual(provider.provider_id, "gmail")


class MailProviderInterfaceTests(unittest.TestCase):
    """ABC의 형태만 검증 — 실 네트워크 호출 없음."""

    def test_imap_provider_inherits_base(self):
        self.assertTrue(issubclass(ImapMailProvider, MailProvider))

    def test_imap_provider_implements_required_methods(self):
        config = MailConfig()
        provider = ImapMailProvider(config)
        self.assertTrue(callable(getattr(provider, "test_connection", None)))
        self.assertTrue(callable(getattr(provider, "fetch_pdf_attachments", None)))


class MailAttachmentShapeTests(unittest.TestCase):
    def test_default_fetch_result(self):
        result = FetchResult()
        self.assertEqual(result.attachments, [])
        self.assertEqual(result.errors, [])
        self.assertEqual(result.total_mails_checked, 0)

    def test_attachment_dataclass_fields(self):
        from datetime import datetime

        att = MailAttachment(
            message_id="<id@host>",
            subject="subject",
            sender="me@example.com",
            date=datetime(2026, 4, 17, 9, 0),
            filename="report.pdf",
            data=b"%PDF-1.4 stub",
        )
        self.assertEqual(att.filename, "report.pdf")
        self.assertTrue(att.data.startswith(b"%PDF"))


class GraphProviderShapeTests(unittest.TestCase):
    """네트워크 없이 구성 가능한 부분만 검증."""

    def test_graph_constructible_without_msal(self):
        # msal 미설치여도 인스턴스 생성은 가능 (import는 _build_app에서만).
        config = MailConfig(provider="graph", oauth_tenant="common")
        provider = GraphMailProvider(config)
        self.assertEqual(provider.config.oauth_tenant, "common")

    def test_graph_logout_clears_cache(self):
        config = MailConfig(
            provider="graph",
            oauth_account="user@example.com",
            oauth_token_cache_enc="dummy-blob",
        )
        provider = GraphMailProvider(config)
        provider.logout()
        self.assertEqual(config.oauth_account, "")
        self.assertEqual(config.oauth_token_cache_enc, "")

    def test_graph_requires_client_id(self):
        import os

        from app.core.mail.graph_provider import _resolve_client_id

        old = os.environ.pop("MPSEP_GRAPH_CLIENT_ID", None)
        try:
            config = MailConfig(provider="graph", oauth_client_id="")
            self.assertEqual(_resolve_client_id(config), "")
            config.oauth_client_id = "abc-123"
            self.assertEqual(_resolve_client_id(config), "abc-123")
        finally:
            if old is not None:
                os.environ["MPSEP_GRAPH_CLIENT_ID"] = old


class MapiProviderShapeTests(unittest.TestCase):
    """pywin32 미설치 환경에서도 import/구성 가능한 부분만 검증."""

    def test_mapi_constructible_without_pywin32(self):
        config = MailConfig(provider="mapi", mapi_folder_path="Inbox/하위")
        provider = MapiMailProvider(config)
        self.assertEqual(provider.config.mapi_folder_path, "Inbox/하위")

    def test_split_folder_path_handles_separators(self):
        self.assertEqual(_split_folder_path(""), ["Inbox"])
        self.assertEqual(_split_folder_path("Inbox"), ["Inbox"])
        self.assertEqual(_split_folder_path("Inbox/영수증"), ["Inbox", "영수증"])
        self.assertEqual(_split_folder_path("Inbox\\영수증\\2026"), ["Inbox", "영수증", "2026"])
        self.assertEqual(_split_folder_path("/Inbox/"), ["Inbox"])


class GmailProviderShapeTests(unittest.TestCase):
    """네트워크 없이 구성 가능한 부분만 검증."""

    def test_gmail_constructible(self):
        config = MailConfig(provider="gmail", oauth_client_id="abc", oauth_client_secret="xyz")
        provider = GmailMailProvider(config)
        self.assertEqual(provider.config.oauth_client_id, "abc")

    def test_gmail_requires_client_id_and_secret(self):
        import os

        from app.core.mail.gmail_provider import (
            _resolve_client_id,
            _resolve_client_secret,
        )

        old_id = os.environ.pop("MPSEP_GMAIL_CLIENT_ID", None)
        old_secret = os.environ.pop("MPSEP_GMAIL_CLIENT_SECRET", None)
        try:
            cfg = MailConfig(provider="gmail")
            self.assertEqual(_resolve_client_id(cfg), "")
            self.assertEqual(_resolve_client_secret(cfg), "")
            cfg.oauth_client_id = "cid"
            cfg.oauth_client_secret = "csecret"
            self.assertEqual(_resolve_client_id(cfg), "cid")
            self.assertEqual(_resolve_client_secret(cfg), "csecret")
        finally:
            if old_id is not None:
                os.environ["MPSEP_GMAIL_CLIENT_ID"] = old_id
            if old_secret is not None:
                os.environ["MPSEP_GMAIL_CLIENT_SECRET"] = old_secret

    def test_gmail_logout_clears_cache(self):
        config = MailConfig(
            provider="gmail",
            oauth_account="u@gmail.com",
            oauth_token_cache_enc="blob",
        )
        provider = GmailMailProvider(config)
        provider.logout()
        self.assertEqual(config.oauth_account, "")
        self.assertEqual(config.oauth_token_cache_enc, "")

    def test_walk_parts_recursive(self):
        payload = {
            "filename": "",
            "parts": [
                {"filename": "a.pdf", "body": {"attachmentId": "id1"}},
                {
                    "filename": "",
                    "parts": [
                        {"filename": "nested.pdf", "body": {"attachmentId": "id2"}},
                    ],
                },
            ],
        }
        filenames = [p.get("filename") for p in _walk_parts(payload) if p.get("filename")]
        self.assertEqual(sorted(filenames), ["a.pdf", "nested.pdf"])


class MailConfigConfiguredTests(unittest.TestCase):
    def test_imap_requires_server_user_password(self):
        self.assertFalse(MailConfig().is_configured())
        self.assertFalse(MailConfig(server="imap.x.com").is_configured())
        cfg = MailConfig(server="imap.x.com", username="u", encrypted_password="enc")
        self.assertTrue(cfg.is_configured())

    def test_graph_requires_account_and_cache(self):
        self.assertFalse(MailConfig(provider="graph").is_configured())
        self.assertFalse(MailConfig(provider="graph", oauth_account="u@x").is_configured())
        cfg = MailConfig(
            provider="graph", oauth_account="u@x", oauth_token_cache_enc="blob",
        )
        self.assertTrue(cfg.is_configured())

    def test_mapi_defaults_are_configured(self):
        # 기본 Inbox가 지정되어 있으므로 추가 입력 없이도 configured.
        self.assertTrue(MailConfig(provider="mapi").is_configured())

    def test_gmail_requires_account_and_cache(self):
        self.assertFalse(MailConfig(provider="gmail").is_configured())
        cfg = MailConfig(
            provider="gmail", oauth_account="u@gmail.com", oauth_token_cache_enc="blob",
        )
        self.assertTrue(cfg.is_configured())


class BackwardCompatShimTests(unittest.TestCase):
    """mail_fetcher 모듈의 재수출 경로가 유지되는지 확인."""

    def test_legacy_helpers_reexported(self):
        from app.core import mail_fetcher as legacy

        self.assertTrue(callable(legacy.fetch_pdf_attachments))
        self.assertTrue(callable(legacy.test_connection))
        self.assertTrue(callable(legacy.test_connection_plain))
        self.assertTrue(callable(legacy._build_search_criteria))
        self.assertTrue(callable(legacy._parse_time))
        self.assertTrue(callable(legacy.download_attachments))


if __name__ == "__main__":
    unittest.main()
