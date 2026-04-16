from __future__ import annotations

import os
import sys
from PyQt6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QFormLayout,
    QLineEdit,
    QSpinBox,
    QCheckBox,
    QPushButton,
    QLabel,
    QProgressBar,
    QMessageBox,
    QDialogButtonBox,
    QApplication,
    QTabWidget,
    QWidget,
)

from app.core.mail_fetcher import test_connection_plain
from app.core.updater import (
    check_for_updates,
    download_update_asset,
    write_pending_update_marker,
    extract_installer_from_zip,
    launch_silent_update_and_restart,
    verify_installer_sha256,
)
from app.models.config import AppConfig
from app.models.profile import Profile
from app.utils.autostart import set_autostart
from app.utils.crypto import decrypt_password, encrypt_password
from app.utils.logger import get_logger
from app.version import __version__
import webbrowser

logger = get_logger("MPSEP.settings_dialog")


class SettingsDialog(QDialog):
    def __init__(self, config: AppConfig, profile: Profile, parent=None):
        super().__init__(parent)
        self.config = config
        self.profile = profile
        self.setWindowTitle("MPSEP 설정")
        self.resize(620, 520)

        root = QVBoxLayout(self)
        tabs = QTabWidget()
        root.addWidget(tabs, 1)

        mail_page = QWidget()
        mail_form = QFormLayout(mail_page)

        self.server_edit = QLineEdit(profile.mail.server)
        self.provider_combo = QLineEdit("IMAP (다른 방식 준비중)")
        self.provider_combo.setReadOnly(True)
        self.port_spin = QSpinBox()
        self.port_spin.setRange(1, 65535)
        self.port_spin.setValue(profile.mail.port)
        self.user_edit = QLineEdit(profile.mail.username)
        self.pass_edit = QLineEdit("")
        self.pass_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.save_password_check = QCheckBox("비밀번호 저장")
        self.save_password_check.setChecked(profile.mail.save_password)
        self.ssl_check = QCheckBox("SSL/TLS")
        self.ssl_check.setChecked(profile.mail.use_ssl)

        self.auto_start_check = QCheckBox("Windows 시작 시 자동 실행")
        self.auto_start_check.setChecked(config.auto_start)
        self.start_minimized_check = QCheckBox("시작 시 트레이로 최소화")
        self.start_minimized_check.setChecked(config.start_minimized)
        self.show_notifications_check = QCheckBox("자체 시스템 알림 쓰기 (우측 하단 팝업)")
        self.show_notifications_check.setChecked(config.show_notifications)
        self.check_updates_check = QCheckBox("시작 시 새 버전 확인")
        self.check_updates_check.setChecked(config.check_updates_on_startup)
        self.update_url_edit = QLineEdit(config.update_manifest_url)
        self.update_result = QLabel("")
        self.update_progress = QProgressBar()
        self.update_progress.setRange(0, 100)
        self.update_progress.setValue(0)
        self.update_progress.setVisible(False)
        self.check_update_btn = QPushButton("업데이트 확인")
        self.check_update_btn.clicked.connect(self._check_updates_now)
        self.open_update_url_btn = QPushButton("다운로드 페이지 열기")
        self.open_update_url_btn.setEnabled(False)
        self.open_update_url_btn.clicked.connect(self._open_update_url)
        self.download_and_run_btn = QPushButton("업데이트 다운로드 및 실행")
        self.download_and_run_btn.setEnabled(False)
        self.download_and_run_btn.clicked.connect(self._download_and_run_update)
        self._latest_download_url = ""
        self._latest_download_is_zip = False
        self._latest_sha256 = ""
        self._latest_installer_sha256 = ""
        self._latest_version = ""

        mail_form.addRow("메일 방식", self.provider_combo)
        mail_form.addRow("IMAP 서버", self.server_edit)
        mail_form.addRow("포트", self.port_spin)
        mail_form.addRow("계정", self.user_edit)
        mail_form.addRow("비밀번호", self.pass_edit)
        mail_form.addRow("", self.save_password_check)
        mail_form.addRow("", self.ssl_check)

        self.test_result = QLabel("")
        test_btn = QPushButton("연결 테스트")
        test_btn.clicked.connect(self._test_connection)
        mail_form.addRow("", test_btn)
        mail_form.addRow("", self.test_result)

        app_page = QWidget()
        app_form = QFormLayout(app_page)
        app_form.addRow("앱 옵션", self.auto_start_check)
        app_form.addRow("", self.start_minimized_check)
        app_form.addRow("", self.show_notifications_check)
        app_form.addRow("", self.check_updates_check)
        app_form.addRow("업데이트 정보 URL", self.update_url_edit)
        app_form.addRow("", self.check_update_btn)
        app_form.addRow("", self.open_update_url_btn)
        app_form.addRow("", self.download_and_run_btn)
        app_form.addRow("", self.update_progress)
        app_form.addRow("", self.update_result)

        tabs.addTab(mail_page, "메일 연결")
        tabs.addTab(app_page, "앱/업데이트")

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("확인")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("취소")
        buttons.setCenterButtons(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def _test_connection(self) -> None:
        password = self._get_test_password()
        if not password:
            self.test_result.setText("❌ 비밀번호를 입력하거나 저장 옵션을 켜고 저장된 비밀번호를 사용하세요.")
            return

        ok, msg = test_connection_plain(
            server=self.server_edit.text().strip(),
            port=self.port_spin.value(),
            username=self.user_edit.text().strip(),
            password=password,
            use_ssl=self.ssl_check.isChecked(),
        )
        self.test_result.setText(("✅ " if ok else "❌ ") + msg)

    def apply(self) -> None:
        self.profile.mail.server = self.server_edit.text().strip()
        self.profile.mail.port = self.port_spin.value()
        self.profile.mail.username = self.user_edit.text().strip()
        self.profile.mail.save_password = self.save_password_check.isChecked()
        if self.profile.mail.save_password:
            if self.pass_edit.text():
                self.profile.mail.encrypted_password = encrypt_password(self.pass_edit.text())
        else:
            self.profile.mail.encrypted_password = ""
        self.profile.mail.use_ssl = self.ssl_check.isChecked()

        new_auto_start = self.auto_start_check.isChecked()
        if new_auto_start != self.config.auto_start:
            try:
                set_autostart(new_auto_start)
                logger.info("자동 시작 레지스트리 %s", "등록" if new_auto_start else "해제")
            except Exception as exc:
                logger.error("자동 시작 레지스트리 변경 실패: %s", exc)
        self.config.auto_start = new_auto_start
        self.config.start_minimized = self.start_minimized_check.isChecked()
        self.config.show_notifications = self.show_notifications_check.isChecked()
        self.config.check_updates_on_startup = self.check_updates_check.isChecked()
        self.config.update_manifest_url = self.update_url_edit.text().strip()

    def _get_test_password(self) -> str:
        if self.pass_edit.text():
            return self.pass_edit.text()
        if self.save_password_check.isChecked() and self.profile.mail.encrypted_password:
            try:
                return decrypt_password(self.profile.mail.encrypted_password)
            except Exception:
                return ""
        return ""

    def _check_updates_now(self) -> None:
        manifest_url = self.update_url_edit.text().strip()
        if not manifest_url:
            QMessageBox.information(self, "MPSEP", "업데이트 정보 URL을 입력하세요.")
            return

        self.update_result.setText("확인 중...")
        info = check_for_updates(current_version=__version__, manifest_url=manifest_url)

        if info.available:
            if info.download_url_zip:
                self._latest_download_url = info.download_url_zip
                self._latest_download_is_zip = True
                self._latest_sha256 = info.zip_sha256
            else:
                self._latest_download_url = info.download_url
                self._latest_download_is_zip = False
                self._latest_sha256 = info.sha256
            self._latest_installer_sha256 = info.sha256
            self._latest_version = info.latest_version
            self.open_update_url_btn.setEnabled(bool(self._latest_download_url))
            self.download_and_run_btn.setEnabled(bool(self._latest_download_url))
            msg = f"새 버전 {info.latest_version}이 있습니다."
            if info.notes:
                msg += f" ({info.notes})"
            if self._latest_download_is_zip:
                msg += " [ZIP 배포]"
            self.update_result.setText(msg)
            return

        self._latest_download_url = ""
        self._latest_download_is_zip = False
        self._latest_sha256 = ""
        self._latest_installer_sha256 = ""
        self._latest_version = ""
        self.open_update_url_btn.setEnabled(False)
        self.download_and_run_btn.setEnabled(False)
        if info.latest_version:
            self.update_result.setText(f"최신 버전입니다. (현재 v{__version__})")
        else:
            if info.error:
                self.update_result.setText(f"업데이트 정보를 가져오지 못했습니다. ({info.error})")
            else:
                self.update_result.setText("업데이트 정보를 가져오지 못했습니다.")

    def _open_update_url(self) -> None:
        if not self._latest_download_url:
            return
        ok = webbrowser.open(self._latest_download_url)
        if not ok:
            QMessageBox.warning(self, "MPSEP", "브라우저에서 다운로드 URL을 열지 못했습니다.")

    def _download_and_run_update(self) -> None:
        if not self._latest_download_url:
            return

        answer = QMessageBox.question(
            self,
            "MPSEP 업데이트",
            "설치 파일을 다운로드하고 실행하시겠습니까?\n실행 전 현재 작업을 저장하세요.",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        self.update_result.setText("1/4 다운로드 중...")
        self.update_progress.setVisible(True)
        self.update_progress.setRange(0, 100)
        self.update_progress.setValue(0)
        try:
            def on_progress(read_size: int, total_size: int) -> None:
                if total_size <= 0:
                    self.update_progress.setRange(0, 0)
                    self.update_result.setText("1/4 다운로드 중... (용량 계산 중)")
                else:
                    self.update_progress.setRange(0, 100)
                    percent = max(0, min(100, int(read_size * 100 / total_size)))
                    self.update_progress.setValue(percent)
                    self.update_result.setText(f"1/4 다운로드 중... ({percent}%)")
                QApplication.processEvents()

            downloaded_path = download_update_asset(
                self._latest_download_url,
                progress_callback=on_progress,
            )
            self.update_result.setText("2/4 다운로드 파일 해시 검증 중...")
            if not verify_installer_sha256(downloaded_path, self._latest_sha256):
                raise RuntimeError("다운로드 파일 해시가 manifest 정보와 일치하지 않습니다.")
            installer_path = downloaded_path
            if self._latest_download_is_zip:
                self.update_result.setText("3/4 설치 파일 준비 중... (ZIP 압축 해제)")
                installer_path = extract_installer_from_zip(downloaded_path)
            else:
                self.update_result.setText("3/4 설치 파일 준비 중...")
            self.update_result.setText("3/4 설치 파일 해시 검증 중...")
            if not verify_installer_sha256(installer_path, self._latest_installer_sha256):
                raise RuntimeError("설치 파일 해시가 manifest 정보와 일치하지 않습니다.")
            self.update_progress.setRange(0, 100)
            self.update_progress.setValue(100)
            self.update_result.setText("4/4 설치 준비 완료. 설치 프로세스를 시작합니다...")
        except Exception as exc:
            logger.error("업데이트 다운로드 실패: %s", exc)
            QMessageBox.warning(self, "MPSEP", f"업데이트 다운로드 실패: {exc}")
            self.update_result.setText("업데이트 다운로드 실패")
            self.update_progress.setVisible(False)
            return

        try:
            write_pending_update_marker(getattr(self, "_latest_version", "") or "")
            launch_silent_update_and_restart(
                installer_path=installer_path,
                app_executable=sys.executable,
                app_pid=os.getpid(),
            )
            # 진행 라벨 "4/4 설치 준비 완료..."이 이미 상태를 전달하므로
            # 별도의 시작 알림 다이얼로그는 제거 (앱이 곧 종료됨).
            app = QApplication.instance()
            if app is not None:
                app.quit()
        except Exception as exc:
            logger.error("업데이트 설치 파일 실행 실패: %s", exc)
            QMessageBox.warning(self, "MPSEP", f"설치 파일 실행 실패: {exc}")
            self.update_progress.setVisible(False)
