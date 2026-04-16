"""
MPSEP OAuth Loopback 다이얼로그 — Google Gmail (Phase D)

`GmailMailProvider.begin_loopback_login()`으로 로컬 HTTP 서버를 띄우고,
`complete_loopback_login()`을 워커 스레드에서 대기한다. Device Code와 달리
사용자에게 보여줄 코드/URL이 없으므로 "브라우저 로그인 대기" 스피너만 표시한다.
"""

from __future__ import annotations

import webbrowser

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from app.core.mail.gmail_provider import GmailMailProvider


class _LoopbackWorker(QThread):
    finished_ok = pyqtSignal(str)
    finished_fail = pyqtSignal(str)

    def __init__(self, provider: GmailMailProvider, context: dict):
        super().__init__()
        self._provider = provider
        self._context = context

    def run(self) -> None:  # noqa: D401
        try:
            ok, msg = self._provider.complete_loopback_login(self._context)
            (self.finished_ok if ok else self.finished_fail).emit(msg)
        except Exception as exc:
            self.finished_fail.emit(str(exc))


class OAuthLoopbackDialog(QDialog):
    """Gmail OAuth2 loopback 진행 다이얼로그."""

    def __init__(self, provider: GmailMailProvider, parent=None):
        super().__init__(parent)
        self._provider = provider
        self._worker: _LoopbackWorker | None = None
        self._context: dict | None = None

        self.setWindowTitle("Google 계정 로그인")
        self.resize(480, 220)

        root = QVBoxLayout(self)

        self.status_label = QLabel("Google 로그인 준비 중...")
        self.status_label.setWordWrap(True)
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.status_label)

        info = QLabel(
            "브라우저에서 Google 계정으로 로그인하고 MPSEP의 읽기 권한(Mail readonly)을 승인하세요."
            "\n로그인이 끝나면 이 창이 자동으로 닫힙니다."
        )
        info.setWordWrap(True)
        info.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(info)

        root.addStretch(1)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.reopen_btn = QPushButton("브라우저 다시 열기")
        self.reopen_btn.clicked.connect(self._reopen_browser)
        btn_row.addWidget(self.reopen_btn)
        self.cancel_btn = QPushButton("취소")
        self.cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(self.cancel_btn)
        root.addLayout(btn_row)

        self._bootstrap()

    def _bootstrap(self) -> None:
        try:
            self._context = self._provider.begin_loopback_login()
        except Exception as exc:
            self.status_label.setText(f"❌ 로그인 초기화 실패: {exc}")
            self.reopen_btn.setEnabled(False)
            return
        self.status_label.setText("브라우저 로그인을 기다리는 중...")
        self._worker = _LoopbackWorker(self._provider, self._context)
        self._worker.finished_ok.connect(self._on_ok)
        self._worker.finished_fail.connect(self._on_fail)
        self._worker.start()

    def _reopen_browser(self) -> None:
        if self._context and self._context.get("auth_url"):
            webbrowser.open(self._context["auth_url"])

    def _on_ok(self, message: str) -> None:
        self.status_label.setText(f"✅ {message}")
        self.accept()

    def _on_fail(self, message: str) -> None:
        self.status_label.setText(f"❌ {message}")
        self.cancel_btn.setText("닫기")

    def reject(self) -> None:
        if self._context:
            server = self._context.get("server")
            if server is not None:
                try:
                    server.shutdown()
                    server.server_close()
                except Exception:
                    pass
        if self._worker and self._worker.isRunning():
            try:
                self._worker.finished_ok.disconnect(self._on_ok)
                self._worker.finished_fail.disconnect(self._on_fail)
            except Exception:
                pass
        super().reject()
