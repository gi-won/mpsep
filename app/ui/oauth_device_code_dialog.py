"""
MPSEP OAuth Device Code 다이얼로그 — Microsoft Graph (Phase B)

`GraphMailProvider.begin_device_login()`으로 받은 flow를 사용자에게 보여주고
`complete_device_login()`을 워커 스레드에서 대기한다.
"""

from __future__ import annotations

import webbrowser

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from app.core.mail.graph_provider import GraphMailProvider


class _DeviceCodeWorker(QThread):
    """MSAL의 blocking 폴링(`acquire_token_by_device_flow`)을 감싸는 워커."""

    finished_ok = pyqtSignal(str)
    finished_fail = pyqtSignal(str)

    def __init__(self, provider: GraphMailProvider, flow: dict):
        super().__init__()
        self._provider = provider
        self._flow = flow

    def run(self) -> None:  # noqa: D401 (override)
        try:
            ok, msg = self._provider.complete_device_login(self._flow)
            if ok:
                self.finished_ok.emit(msg)
            else:
                self.finished_fail.emit(msg)
        except Exception as exc:
            self.finished_fail.emit(str(exc))


class OAuthDeviceCodeDialog(QDialog):
    """Microsoft 365 Device Code 로그인 다이얼로그."""

    def __init__(self, provider: GraphMailProvider, parent=None):
        super().__init__(parent)
        self._provider = provider
        self._worker: _DeviceCodeWorker | None = None
        self._flow: dict | None = None

        self.setWindowTitle("Microsoft 365 로그인")
        self.resize(520, 360)

        root = QVBoxLayout(self)

        self.status_label = QLabel("디바이스 코드 준비 중...")
        self.status_label.setWordWrap(True)
        root.addWidget(self.status_label)

        root.addWidget(QLabel("1) 아래 주소를 브라우저에서 여세요."))
        url_row = QHBoxLayout()
        self.url_edit = QLineEdit()
        self.url_edit.setReadOnly(True)
        url_row.addWidget(self.url_edit, 1)
        self.open_btn = QPushButton("브라우저 열기")
        self.open_btn.clicked.connect(self._open_browser)
        url_row.addWidget(self.open_btn)
        root.addLayout(url_row)

        root.addWidget(QLabel("2) 아래 코드를 입력하세요."))
        code_row = QHBoxLayout()
        self.code_edit = QLineEdit()
        self.code_edit.setReadOnly(True)
        self.code_edit.setAlignment(Qt.AlignmentFlag.AlignCenter)
        code_font = self.code_edit.font()
        code_font.setPointSize(max(12, code_font.pointSize() + 6))
        code_font.setBold(True)
        self.code_edit.setFont(code_font)
        code_row.addWidget(self.code_edit, 1)
        self.copy_btn = QPushButton("코드 복사")
        self.copy_btn.clicked.connect(self._copy_code)
        code_row.addWidget(self.copy_btn)
        root.addLayout(code_row)

        root.addWidget(QLabel("3) 브라우저에서 로그인과 권한 승인이 끝나면 이 창이 자동으로 닫힙니다."))

        root.addStretch(1)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.cancel_btn = QPushButton("취소")
        self.cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(self.cancel_btn)
        root.addLayout(btn_row)

        self._bootstrap()

    # ------------------------------------------------------------------

    def _bootstrap(self) -> None:
        try:
            self._flow = self._provider.begin_device_login()
        except Exception as exc:
            self.status_label.setText(f"❌ 디바이스 코드 요청 실패: {exc}")
            self.url_edit.setEnabled(False)
            self.code_edit.setEnabled(False)
            self.open_btn.setEnabled(False)
            self.copy_btn.setEnabled(False)
            return

        self.url_edit.setText(self._flow.get("verification_uri", ""))
        self.code_edit.setText(self._flow.get("user_code", ""))
        expires = int(self._flow.get("expires_in", 0) or 0)
        if expires:
            self.status_label.setText(f"로그인 대기 중... (최대 {expires}초)")
        else:
            self.status_label.setText("로그인 대기 중...")

        self._worker = _DeviceCodeWorker(self._provider, self._flow)
        self._worker.finished_ok.connect(self._on_ok)
        self._worker.finished_fail.connect(self._on_fail)
        self._worker.start()

    def _open_browser(self) -> None:
        url = self.url_edit.text().strip()
        if url:
            webbrowser.open(url)

    def _copy_code(self) -> None:
        QApplication.clipboard().setText(self.code_edit.text())
        self.status_label.setText("코드가 클립보드에 복사되었습니다. 브라우저에 붙여넣으세요.")

    def _on_ok(self, message: str) -> None:
        self.status_label.setText(f"✅ {message}")
        self.accept()

    def _on_fail(self, message: str) -> None:
        self.status_label.setText(f"❌ {message}")
        self.cancel_btn.setText("닫기")

    def reject(self) -> None:
        if self._worker and self._worker.isRunning():
            # MSAL 내부 폴링은 중단할 수 없으므로 신호만 분리한다.
            try:
                self._worker.finished_ok.disconnect(self._on_ok)
                self._worker.finished_fail.disconnect(self._on_fail)
            except Exception:
                pass
        super().reject()
