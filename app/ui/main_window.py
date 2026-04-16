from __future__ import annotations

import os
import sys
import threading

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import (
    QApplication,
    QLabel,
    QHBoxLayout,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.core.pipeline import PipelineRunner, StepEvent
from app.core.updater import (
    UpdateInfo,
    check_for_updates,
    download_update_asset,
    extract_installer_from_zip,
    launch_silent_update_and_restart,
    verify_installer_sha256,
    write_pending_update_marker,
)
from app.models.config import AppConfig
from app.models.history import HistoryItem
from app.models.profile import Profile
from app.ui.history_widget import HistoryWidget
from app.ui.profile_editor import ProfileEditorDialog
from app.ui.settings_dialog import SettingsDialog
from app.ui.step_progress import StepProgressWidget
from app.ui.toast_widget import UpdateActionToast, get_toast_manager
from app.utils.file_utils import open_folder_in_explorer
from app.utils.logger import get_logger
from app.version import __version__

logger = get_logger("MPSEP.main_window")


class _Bridge(QObject):
    step = pyqtSignal(object)
    done = pyqtSignal(str)
    alert = pyqtSignal(str)
    update_checked = pyqtSignal(object, bool)


class MainWindow(QMainWindow):
    def __init__(self, config: AppConfig):
        super().__init__()
        self.config = config
        self.runner = PipelineRunner(config)
        self._running = False
        self.minimize_to_tray = True

        self._update_check_running = False
        self._latest_update_info: UpdateInfo | None = None
        self._update_download_url = ""
        self._update_download_is_zip = False
        self._update_download_sha256 = ""
        self._update_installer_sha256 = ""
        self._update_toast: UpdateActionToast | None = None

        self.bridge = _Bridge()
        self.bridge.step.connect(self._on_step_event)
        self.bridge.done.connect(self._on_run_done)
        self.bridge.alert.connect(self._on_alert)
        self.bridge.update_checked.connect(self._on_update_checked)

        self.setWindowTitle("MPSEP")
        self.resize(980, 700)
        from app.utils.file_utils import resource_path
        icon_path = resource_path("resources", "icons", "app.ico")
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))

        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)

        layout.addWidget(QLabel("작업 순서: 실행 탭에서 프로필 선택/실행 → 처리 내역 확인 → 도구 탭에서 업데이트/앱 설정"))

        tabs = QTabWidget()
        layout.addWidget(tabs, 1)

        run_page = QWidget()
        run_layout = QVBoxLayout(run_page)

        self.mail_banner = QWidget()
        banner_layout = QHBoxLayout(self.mail_banner)
        banner_layout.setContentsMargins(10, 6, 10, 6)
        self.mail_banner_label = QLabel()
        self.mail_banner_label.setWordWrap(True)
        banner_layout.addWidget(self.mail_banner_label, 1)
        self.mail_banner_btn = QPushButton("프로필 열기")
        self.mail_banner_btn.clicked.connect(self.edit_selected_profile)
        banner_layout.addWidget(self.mail_banner_btn)
        self.mail_banner.setStyleSheet(
            "QWidget { background-color: #fff4cc; border: 1px solid #e0b84f; border-radius: 4px; }"
            "QLabel { background: transparent; border: none; color: #5a4400; }"
        )
        self.mail_banner.hide()
        run_layout.addWidget(self.mail_banner)

        run_layout.addWidget(QLabel("자동화 프로필"))
        self.profile_table = QTableWidget(0, 4)
        self.profile_table.setHorizontalHeaderLabels(["활성", "이름", "유형", "시간대"])
        self.profile_table.horizontalHeader().setStretchLastSection(True)
        self.profile_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.profile_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        run_layout.addWidget(self.profile_table)

        run_btn_row = QHBoxLayout()
        self.run_all_btn = QPushButton("전체 실행")
        self.run_selected_btn = QPushButton("선택 실행")
        run_btn_row.addWidget(self.run_all_btn)
        run_btn_row.addWidget(self.run_selected_btn)
        run_btn_row.addStretch(1)
        run_layout.addLayout(run_btn_row)

        profile_btn_row = QHBoxLayout()
        self.add_profile_btn = QPushButton("프로필 추가")
        self.edit_profile_btn = QPushButton("프로필 편집")
        self.delete_profile_btn = QPushButton("프로필 삭제")
        self.toggle_profile_btn = QPushButton("활성/비활성")
        profile_btn_row.addWidget(self.add_profile_btn)
        profile_btn_row.addWidget(self.edit_profile_btn)
        profile_btn_row.addWidget(self.delete_profile_btn)
        profile_btn_row.addWidget(self.toggle_profile_btn)
        profile_btn_row.addStretch(1)
        run_layout.addLayout(profile_btn_row)

        run_layout.addWidget(QLabel("진행 상태"))
        self.step_widget = StepProgressWidget()
        run_layout.addWidget(self.step_widget)

        self.status_label = QLabel("대기 중")
        run_layout.addWidget(self.status_label)

        history_page = QWidget()
        history_layout = QVBoxLayout(history_page)
        history_layout.addWidget(QLabel("최근 처리 내역 (10건)"))
        self.history_widget = HistoryWidget()
        history_layout.addWidget(self.history_widget)

        tools_page = QWidget()
        tools_layout = QVBoxLayout(tools_page)
        tools_layout.addWidget(QLabel("도구"))
        tool_btn_row = QHBoxLayout()
        self.settings_btn = QPushButton("설정")
        self.update_btn = QPushButton("업데이트 확인")
        self.open_download_btn = QPushButton("수신 폴더")
        self.open_output_btn = QPushButton("완료 폴더")
        self.about_btn = QPushButton("정보")
        tool_btn_row.addWidget(self.settings_btn)
        tool_btn_row.addWidget(self.update_btn)
        tool_btn_row.addWidget(self.open_download_btn)
        tool_btn_row.addWidget(self.open_output_btn)
        tool_btn_row.addStretch(1)
        tool_btn_row.addWidget(self.about_btn)
        tools_layout.addLayout(tool_btn_row)
        tools_layout.addStretch(1)

        tabs.addTab(run_page, "실행")
        tabs.addTab(history_page, "처리 내역")
        tabs.addTab(tools_page, "도구")

        self.run_all_btn.clicked.connect(self.run_all_profiles)
        self.run_selected_btn.clicked.connect(self.run_selected_profile)
        self.add_profile_btn.clicked.connect(self.add_profile)
        self.edit_profile_btn.clicked.connect(self.edit_selected_profile)
        self.delete_profile_btn.clicked.connect(self.delete_selected_profile)
        self.toggle_profile_btn.clicked.connect(self.toggle_selected_profile_enabled)
        self.settings_btn.clicked.connect(self.open_settings)
        self.update_btn.clicked.connect(self._handle_update_button_click)
        self.open_download_btn.clicked.connect(lambda: self._open_folder("download"))
        self.open_output_btn.clicked.connect(lambda: self._open_folder("output"))
        self.about_btn.clicked.connect(self.show_about)
        self.history_widget.retry_requested.connect(self.retry_history_item)
        self.profile_table.cellDoubleClicked.connect(lambda *_: self.edit_selected_profile())
        self.profile_table.currentCellChanged.connect(self._on_profile_selection_changed)

        self.refresh()

        if self.config.check_updates_on_startup:
            self.check_updates(triggered_by_user=False)

    def closeEvent(self, event) -> None:  # type: ignore[override]
        if self.minimize_to_tray:
            event.ignore()
            self.hide()
            return
        super().closeEvent(event)

    def show_from_tray(self) -> None:
        """트레이에서 창을 열 때 작업표시줄/포커스가 확실히 복원되도록 처리."""
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()

    def refresh(self) -> None:
        profiles = self.config.profiles
        self.profile_table.setRowCount(len(profiles))
        for row, profile in enumerate(profiles):
            self.profile_table.setItem(row, 0, QTableWidgetItem("☑" if profile.enabled else "☐"))
            self.profile_table.setItem(row, 1, QTableWidgetItem(profile.name))
            self.profile_table.setItem(row, 2, QTableWidgetItem(profile.stamp_type_label))
            self.profile_table.setItem(row, 3, QTableWidgetItem(profile.schedule_label))
        if profiles and self.profile_table.currentRow() < 0:
            self.profile_table.selectRow(0)
        self._sync_step_order_with_selected_profile()
        self.history_widget.set_items(self.config.history.items)
        self._refresh_mail_banner()

    def _refresh_mail_banner(self) -> None:
        """메일 미설정 프로필을 상단 배너로 안내한다 (실행 버튼은 잠그지 않음)."""
        unconfigured = [p for p in self.config.profiles if not p.mail.is_configured()]
        if not unconfigured:
            self.mail_banner.hide()
            return
        names = ", ".join(p.name for p in unconfigured)
        self.mail_banner_label.setText(
            f"⚠ 메일 연결이 설정되지 않은 프로필: {names} — 실행하려면 프로필 편집에서 메일 공급자 로그인 또는 계정 정보를 입력하세요."
        )
        self.mail_banner.show()

    def run_all_profiles(self) -> None:
        if self._running:
            return
        runnable = [p for p in self.config.get_active_profiles() if p.mail.is_configured()]
        if not runnable:
            QMessageBox.information(
                self,
                "MPSEP",
                "실행 가능한 프로필이 없습니다. 메일 공급자 로그인 또는 계정 정보를 먼저 입력하세요.",
            )
            return
        self._running = True
        first_profile = next(iter(self.config.get_active_profiles()), None)
        if first_profile:
            self.step_widget.set_steps(["fetch"] + first_profile.enabled_processing_steps)
        self.step_widget.reset()
        self.status_label.setText("실행 중...")

        def task() -> None:
            try:
                summaries = self.runner.run_active_profiles(on_step=self.bridge.step.emit)
                errors = [err for s in summaries for err in s.errors]
                total_found = sum(s.found_attachments for s in summaries)
                total_success = sum(s.success_count for s in summaries)
                if errors:
                    self.bridge.alert.emit("\n".join(errors[:5]))
                    self.bridge.done.emit("전체 실행 미완료 (오류 발생)")
                elif total_found == 0:
                    self.bridge.done.emit("전체 실행 완료: 처리할 새 메일(PDF)이 없습니다.")
                else:
                    self.bridge.done.emit(f"전체 실행 완료 (성공 {total_success}건)")
            except Exception as exc:
                self.bridge.alert.emit(f"예기치 않은 오류: {exc}")
                self.bridge.done.emit("전체 실행 중 오류 발생")

        threading.Thread(target=task, daemon=True).start()

    def run_selected_profile(self) -> None:
        if self._running:
            return
        profile = self._selected_profile()
        if not profile:
            QMessageBox.information(self, "MPSEP", "실행할 프로필을 선택하세요.")
            return
        if not profile.mail.is_configured():
            QMessageBox.information(
                self,
                "MPSEP",
                f"'{profile.name}' 프로필의 메일 연결이 설정되지 않았습니다. 프로필 편집에서 메일 공급자 정보를 먼저 입력하세요.",
            )
            return

        self._running = True
        self.step_widget.set_steps(["fetch"] + profile.enabled_processing_steps)
        self.step_widget.reset()
        self.status_label.setText(f"실행 중: {profile.name}")

        def task() -> None:
            try:
                summary = self.runner.run_profile(
                    profile,
                    on_step=self.bridge.step.emit,
                    ignore_time_filter=True,
                )
                if summary.errors:
                    self.bridge.alert.emit("\n".join(summary.errors[:5]))
                    self.bridge.done.emit(f"선택 실행 미완료: {profile.name}")
                elif summary.found_attachments == 0:
                    self.bridge.done.emit(f"{profile.name}: 처리할 새 메일(PDF)이 없습니다.")
                else:
                    self.bridge.done.emit(f"선택 실행 완료: {profile.name} (성공 {summary.success_count}건)")
            except Exception as exc:
                self.bridge.alert.emit(f"예기치 않은 오류: {exc}")
                self.bridge.done.emit(f"선택 실행 중 오류 발생: {profile.name}")

        threading.Thread(target=task, daemon=True).start()

    def run_profile_by_id(self, profile_id: str) -> None:
        profile = self.config.get_profile(profile_id)
        if not profile or self._running:
            return
        self._running = True
        self.step_widget.set_steps(["fetch"] + profile.enabled_processing_steps)

        def task() -> None:
            try:
                summary = self.runner.run_profile(profile, on_step=self.bridge.step.emit)
                if summary.errors:
                    self.bridge.alert.emit("\n".join(summary.errors[:5]))
                    self.bridge.done.emit(f"스케줄 실행 미완료: {profile.name}")
                elif summary.found_attachments == 0:
                    self.bridge.done.emit(f"{profile.name}: 처리할 새 메일(PDF)이 없습니다.")
                else:
                    self.bridge.done.emit(f"스케줄 실행 완료: {profile.name} (성공 {summary.success_count}건)")
            except Exception as exc:
                self.bridge.alert.emit(f"예기치 않은 오류: {exc}")
                self.bridge.done.emit(f"스케줄 실행 중 오류 발생: {profile.name}")

        threading.Thread(target=task, daemon=True).start()

    def retry_history_item(self, item: HistoryItem) -> None:
        profile = self.config.get_profile(item.profile_id)
        if not profile:
            QMessageBox.warning(self, "MPSEP", "해당 프로필을 찾을 수 없습니다.")
            return
        self.run_profile_by_id(profile.id)

    def open_settings(self) -> None:
        profile = self._selected_profile()
        if not profile:
            QMessageBox.warning(self, "MPSEP", "설정할 프로필을 선택하세요.")
            return
        dialog = SettingsDialog(self.config, profile, self)
        if dialog.exec():
            dialog.apply()
            self.config.save()
            self.refresh()

    def _open_folder(self, folder_type: str) -> None:
        profile = self._selected_profile()
        if not profile:
            return
        target = profile.paths.download_folder if folder_type == "download" else profile.paths.output_folder
        if not target:
            QMessageBox.information(self, "MPSEP", "경로가 설정되지 않았습니다.")
            return
        open_folder_in_explorer(target)

    def _selected_profile(self) -> Profile | None:
        row = self.profile_table.currentRow()
        if 0 <= row < len(self.config.profiles):
            return self.config.profiles[row]
        if self.config.profiles:
            return self.config.profiles[0]
        return None

    def add_profile(self) -> None:
        profile = Profile()
        dialog = ProfileEditorDialog(profile, self)
        if dialog.exec():
            dialog.apply()
            self.config.add_profile(profile)
            self.config.save()
            self.refresh()

    def edit_selected_profile(self) -> None:
        profile = self._selected_profile()
        if not profile:
            QMessageBox.information(self, "MPSEP", "편집할 프로필이 없습니다.")
            return
        dialog = ProfileEditorDialog(profile, self)
        if dialog.exec():
            dialog.apply()
            self.config.save()
            self.refresh()

    def delete_selected_profile(self) -> None:
        profile = self._selected_profile()
        if not profile:
            return
        answer = QMessageBox.question(self, "MPSEP", f"프로필 '{profile.name}'을(를) 삭제하시겠습니까?")
        if answer == QMessageBox.StandardButton.Yes:
            self.config.remove_profile(profile.id)
            self.config.save()
            self.refresh()

    def toggle_selected_profile_enabled(self) -> None:
        profile = self._selected_profile()
        if not profile:
            return
        profile.enabled = not profile.enabled
        self.config.save()
        self.refresh()

    def _on_profile_selection_changed(self, *_args) -> None:
        self._sync_step_order_with_selected_profile()

    def _sync_step_order_with_selected_profile(self) -> None:
        profile = self._selected_profile()
        if profile:
            self.step_widget.set_steps(["fetch"] + profile.enabled_processing_steps)
        else:
            self.step_widget.set_steps(["fetch", "download", "stamp", "save", "print"])

    def _on_step_event(self, event: StepEvent) -> None:
        if event.step in self.step_widget.STEPS and event.status == "done":
            self.step_widget.mark_step(event.step, success=True)
        elif event.step in self.step_widget.STEPS and event.status == "failed":
            self.step_widget.mark_step(event.step, success=False)
        if event.status == "failed":
            self.status_label.setText(f"실패: {event.message}")
        elif event.message:
            self.status_label.setText(event.message)

    def _on_run_done(self, message: str) -> None:
        self._running = False
        self.config.save()
        self.step_widget.reset()
        self.refresh()
        self.status_label.setText(message)

    def _on_alert(self, message: str) -> None:
        QMessageBox.warning(self, "MPSEP 실행 오류", message)

    def show_about(self) -> None:
        QMessageBox.about(self, "프로그램 정보", f"MPSEP v{__version__}\n\nDeveloped by Cellesta soft")

    def _handle_update_button_click(self) -> None:
        if self._latest_update_info and self._latest_update_info.available:
            self._download_and_install_update_from_main()
            return
        self.check_updates(triggered_by_user=True)

    def check_updates(self, triggered_by_user: bool) -> None:
        if self._update_check_running:
            return
        if not self.config.update_manifest_url:
            if triggered_by_user:
                QMessageBox.information(self, "MPSEP", "업데이트 정보 URL이 비어 있습니다.")
            return
        self._update_check_running = True
        self.update_btn.setEnabled(False)
        self.update_btn.setText("확인 중...")
        self.status_label.setText("업데이트 확인 중...")

        def task() -> None:
            info = check_for_updates(
                current_version=__version__,
                manifest_url=self.config.update_manifest_url,
            )
            self.bridge.update_checked.emit(info, triggered_by_user)

        threading.Thread(target=task, daemon=True).start()

    def _on_update_checked(self, info: UpdateInfo, triggered_by_user: bool) -> None:
        self._update_check_running = False
        self.update_btn.setEnabled(True)
        if info.available:
            self._latest_update_info = info
            if info.download_url_zip:
                self._update_download_url = info.download_url_zip
                self._update_download_is_zip = True
                self._update_download_sha256 = info.zip_sha256
            else:
                self._update_download_url = info.download_url
                self._update_download_is_zip = False
                self._update_download_sha256 = info.sha256
            self._update_installer_sha256 = info.sha256
            self.update_btn.setText(f"업데이트 설치 (v{info.latest_version})")
            self.status_label.setText(f"새 버전 v{info.latest_version} 사용 가능")
            self._show_update_toast(info)
            return

        self._latest_update_info = None
        self._update_download_url = ""
        self._update_download_is_zip = False
        self._update_download_sha256 = ""
        self._update_installer_sha256 = ""
        self.update_btn.setText("업데이트 확인")
        if triggered_by_user:
            if info.error:
                QMessageBox.warning(self, "MPSEP", f"업데이트 정보를 가져오지 못했습니다.\n{info.error}")
            else:
                QMessageBox.information(self, "MPSEP", f"최신 버전입니다. (현재 v{__version__})")
        self.status_label.setText("업데이트: 최신 버전")

    def _show_update_toast(self, info: UpdateInfo) -> None:
        if self._update_toast and self._update_toast.isVisible():
            self._update_toast.close()
        manager = get_toast_manager()
        if manager is not None:
            toast = manager.show_update_action_toast(info.latest_version, info.notes)
        else:
            # Fallback (shouldn't happen once main() wires the manager).
            toast = UpdateActionToast(info.latest_version, info.notes)
            toast.show_toast()
        # Toast-initiated install is a direct, explicit action — skip the
        # confirmation dialog path (see _download_and_install_update_from_main).
        toast.install_clicked.connect(
            lambda: self._download_and_install_update_from_main(confirm=False)
        )
        toast.closed.connect(self._on_update_toast_closed)
        self._update_toast = toast

    def _on_update_toast_closed(self, toast: UpdateActionToast) -> None:
        if self._update_toast is toast:
            self._update_toast = None

    def _download_and_install_update_from_main(self, confirm: bool = True) -> None:
        if not self._update_download_url:
            QMessageBox.information(self, "MPSEP", "먼저 업데이트 확인을 실행하세요.")
            return

        # Main window "업데이트 설치 (vX)" button goes through a confirmation
        # dialog. The toast path passes confirm=False because clicking the
        # toast's "설치" button is already an explicit install intent.
        if confirm:
            answer = QMessageBox.question(
                self,
                "MPSEP 업데이트",
                "업데이트를 다운로드하고 지금 설치하시겠습니까?\n앱이 종료된 뒤 설치가 진행됩니다.",
            )
            if answer != QMessageBox.StandardButton.Yes:
                return

        self.update_btn.setEnabled(False)
        self.status_label.setText("1/4 업데이트 파일 다운로드 중...")
        target_version = (
            self._latest_update_info.latest_version if self._latest_update_info else ""
        )
        try:
            downloaded_path = download_update_asset(self._update_download_url)
            self.status_label.setText("2/4 다운로드 해시 검증 중...")
            if not verify_installer_sha256(downloaded_path, self._update_download_sha256):
                raise RuntimeError("다운로드 파일 해시가 manifest와 일치하지 않습니다.")

            installer_path = downloaded_path
            if self._update_download_is_zip:
                self.status_label.setText("3/4 설치 파일 준비(압축 해제) 중...")
                installer_path = extract_installer_from_zip(downloaded_path)
            else:
                self.status_label.setText("3/4 설치 파일 준비 중...")

            self.status_label.setText("3/4 설치 파일 해시 검증 중...")
            if not verify_installer_sha256(installer_path, self._update_installer_sha256):
                raise RuntimeError("설치 파일 해시가 manifest와 일치하지 않습니다.")

            self.status_label.setText("4/4 설치 시작 준비 완료")
            write_pending_update_marker(target_version)
            launch_silent_update_and_restart(
                installer_path=installer_path,
                app_executable=sys.executable,
                app_pid=os.getpid(),
            )
            # Skip the "업데이트 설치를 시작합니다" dialog — the status label
            # above (4/4) already conveys this, and the app is about to quit.
            qapp = QApplication.instance()
            if qapp:
                qapp.quit()
        except Exception as exc:
            logger.error("메인 업데이트 설치 실패: %s", exc)
            QMessageBox.warning(self, "MPSEP", f"업데이트 설치 실패: {exc}")
            self.status_label.setText("업데이트 실패")
            self.update_btn.setEnabled(True)
