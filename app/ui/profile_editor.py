from __future__ import annotations

import os
from dataclasses import replace

from PyQt6.QtCore import QDate, QTime, Qt
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDateEdit,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QStackedWidget,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from app.core.mail_fetcher import test_connection_plain
from app.core.printer import get_available_printers
from app.models.profile import (
    DEFAULT_PROCESSING_STEPS,
    PROCESSING_STEP_LABELS,
    Profile,
    normalize_enabled_processing_steps,
    normalize_processing_steps,
)
from app.ui.stamp_preview import StampPreviewDialog
from app.utils.crypto import decrypt_password, encrypt_password


class ProcessingStepsDialog(QDialog):
    def __init__(self, ordered_steps: list[str], enabled_steps: list[str], parent=None):
        super().__init__(parent)
        self.setWindowTitle("자동화 순서 설정")
        self.resize(520, 480)

        self._syncing = False
        self._ordered_steps = normalize_processing_steps(ordered_steps)
        self._enabled_steps = normalize_enabled_processing_steps(enabled_steps, self._ordered_steps)
        self._last_valid_order = self._ordered_steps.copy()
        self._last_valid_enabled = self._enabled_steps.copy()

        root = QVBoxLayout(self)
        root.addWidget(QLabel("단계 순서/ON-OFF를 설정하세요. (메일 검색은 항상 첫 단계)"))

        preset_row = QHBoxLayout()
        self.preset_save_only_btn = QPushButton("저장만")
        self.preset_save_print_btn = QPushButton("저장+출력")
        self.preset_print_only_btn = QPushButton("출력만")
        self.preset_full_btn = QPushButton("전체 단계")
        self.preset_save_only_btn.clicked.connect(
            lambda: self._apply_preset(["download", "save"])
        )
        self.preset_save_print_btn.clicked.connect(
            lambda: self._apply_preset(["download", "save", "print"])
        )
        self.preset_print_only_btn.clicked.connect(
            lambda: self._apply_preset(["download", "print"])
        )
        self.preset_full_btn.clicked.connect(
            lambda: self._apply_preset(DEFAULT_PROCESSING_STEPS.copy())
        )
        preset_row.addWidget(self.preset_save_only_btn)
        preset_row.addWidget(self.preset_save_print_btn)
        preset_row.addWidget(self.preset_print_only_btn)
        preset_row.addWidget(self.preset_full_btn)
        preset_row.addStretch(1)
        root.addLayout(preset_row)

        self.steps_list = QListWidget()
        self.steps_list.itemChanged.connect(self._on_item_changed)
        root.addWidget(self.steps_list)

        move_row = QHBoxLayout()
        self.step_up_btn = QPushButton("위로")
        self.step_down_btn = QPushButton("아래로")
        self.step_reset_btn = QPushButton("기본 순서")
        self.step_up_btn.clicked.connect(self._move_step_up)
        self.step_down_btn.clicked.connect(self._move_step_down)
        self.step_reset_btn.clicked.connect(self._reset_order)
        move_row.addWidget(self.step_up_btn)
        move_row.addWidget(self.step_down_btn)
        move_row.addWidget(self.step_reset_btn)
        move_row.addStretch(1)
        root.addLayout(move_row)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("확인")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("취소")
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        self._apply_state(self._ordered_steps, self._enabled_steps)

    def get_result(self) -> tuple[list[str], list[str]]:
        return self._ordered_steps.copy(), self._enabled_steps.copy()

    def _apply_state(self, ordered_steps: list[str], enabled_steps: list[str]) -> None:
        self._syncing = True
        self.steps_list.clear()
        enabled_set = set(enabled_steps)
        for step in ordered_steps:
            item = QListWidgetItem(PROCESSING_STEP_LABELS.get(step, step))
            item.setData(Qt.ItemDataRole.UserRole, step)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(
                Qt.CheckState.Checked if step in enabled_set else Qt.CheckState.Unchecked
            )
            self.steps_list.addItem(item)
        if self.steps_list.count() > 0:
            self.steps_list.setCurrentRow(0)
        self._syncing = False

    def _collect_state(self) -> tuple[list[str], list[str]]:
        order: list[str] = []
        enabled: list[str] = []
        for idx in range(self.steps_list.count()):
            item = self.steps_list.item(idx)
            step = item.data(Qt.ItemDataRole.UserRole)
            if not isinstance(step, str):
                continue
            order.append(step)
            if item.checkState() == Qt.CheckState.Checked:
                enabled.append(step)
        order = normalize_processing_steps(order)
        enabled = normalize_enabled_processing_steps(enabled, order)
        return order, enabled

    def _is_valid(self, ordered_steps: list[str], enabled_steps: list[str]) -> bool:
        enabled_set = set(enabled_steps)
        if not enabled_set:
            return False
        dependencies: dict[str, set[str]] = {
            "download": set(),
            "stamp": {"download"},
            "save": {"download"},
            "print": {"download"},
        }
        done: set[str] = set()
        for step in ordered_steps:
            if step not in enabled_set:
                continue
            if not dependencies[step].intersection(enabled_set).issubset(done):
                return False
            done.add(step)
        return done == enabled_set

    def _remember_if_valid(self) -> bool:
        order, enabled = self._collect_state()
        if not self._is_valid(order, enabled):
            return False
        self._last_valid_order = order
        self._last_valid_enabled = enabled
        return True

    def _on_item_changed(self, _item: QListWidgetItem) -> None:
        if self._syncing:
            return
        if self._remember_if_valid():
            return
        self._apply_state(self._last_valid_order, self._last_valid_enabled)
        QMessageBox.information(self, "단계 설정 안내", "선택한 ON/OFF 조합은 유효하지 않습니다.")

    def _move_step_up(self) -> None:
        row = self.steps_list.currentRow()
        if row <= 0:
            return
        self._syncing = True
        item = self.steps_list.takeItem(row)
        self.steps_list.insertItem(row - 1, item)
        self.steps_list.setCurrentRow(row - 1)
        self._syncing = False
        if self._remember_if_valid():
            return
        self._apply_state(self._last_valid_order, self._last_valid_enabled)
        QMessageBox.information(self, "순서 제한", "해당 순서는 단계 의존성 때문에 사용할 수 없습니다.")

    def _move_step_down(self) -> None:
        row = self.steps_list.currentRow()
        if row < 0 or row >= self.steps_list.count() - 1:
            return
        self._syncing = True
        item = self.steps_list.takeItem(row)
        self.steps_list.insertItem(row + 1, item)
        self.steps_list.setCurrentRow(row + 1)
        self._syncing = False
        if self._remember_if_valid():
            return
        self._apply_state(self._last_valid_order, self._last_valid_enabled)
        QMessageBox.information(self, "순서 제한", "해당 순서는 단계 의존성 때문에 사용할 수 없습니다.")

    def _reset_order(self) -> None:
        self._apply_state(DEFAULT_PROCESSING_STEPS.copy(), DEFAULT_PROCESSING_STEPS.copy())
        self._remember_if_valid()

    def _apply_preset(self, enabled_steps: list[str]) -> None:
        self._apply_state(DEFAULT_PROCESSING_STEPS.copy(), enabled_steps)
        self._remember_if_valid()

    def _on_accept(self) -> None:
        order, enabled = self._collect_state()
        if not self._is_valid(order, enabled):
            QMessageBox.warning(self, "설정 오류", "유효한 자동화 단계 조합을 선택하세요.")
            return
        self._ordered_steps = order
        self._enabled_steps = enabled
        self.accept()


class ProfileEditorDialog(QDialog):
    """자동화 프로필 편집 다이얼로그."""

    def __init__(self, profile: Profile, parent=None):
        super().__init__(parent)
        self.profile = profile
        self._processing_steps = normalize_processing_steps(profile.processing_steps)
        self._enabled_processing_steps = normalize_enabled_processing_steps(
            profile.enabled_processing_steps,
            self._processing_steps,
        )

        self.setWindowTitle("프로필 편집")
        self.resize(1260, 740)

        root = QVBoxLayout(self)
        root.addWidget(QLabel("한 화면에서 전체 설정을 편집할 수 있습니다."))

        content = QHBoxLayout()
        root.addLayout(content, 1)

        col1 = QVBoxLayout()
        col2 = QVBoxLayout()
        col3 = QVBoxLayout()

        col1.addWidget(self._build_basic_group())
        col1.addWidget(self._build_mail_group())
        col1.addWidget(self._build_pipeline_group())
        col1.addStretch(1)

        col2.addWidget(self._build_filter_group())
        col2.addWidget(self._build_path_group())
        col2.addStretch(1)

        col3.addWidget(self._build_stamp_group())
        col3.addWidget(self._build_print_group())
        col3.addStretch(1)

        content.addLayout(col1, 1)
        content.addLayout(col2, 1)
        content.addLayout(col3, 1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("확인")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("취소")
        buttons.setCenterButtons(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        self._sync_ui_state()
        self._refresh_pipeline_summary()

    def _build_pipeline_group(self) -> QGroupBox:
        group = QGroupBox("자동화 순서")
        layout = QVBoxLayout(group)
        layout.addWidget(QLabel("버튼을 눌러 팝업에서 순서/ON-OFF를 설정하세요."))
        self.pipeline_summary_label = QLabel("")
        self.pipeline_summary_label.setWordWrap(True)
        self.open_pipeline_editor_btn = QPushButton("자동화 순서 설정...")
        self.open_pipeline_editor_btn.clicked.connect(self._open_processing_steps_dialog)
        layout.addWidget(self.pipeline_summary_label)
        layout.addWidget(self.open_pipeline_editor_btn)
        return group

    def _refresh_pipeline_summary(self) -> None:
        ordered_text = " → ".join(
            PROCESSING_STEP_LABELS.get(step, step) for step in self._processing_steps
        )
        enabled_text = ", ".join(
            PROCESSING_STEP_LABELS.get(step, step) for step in self._enabled_processing_steps
        )
        if not enabled_text:
            enabled_text = "(없음)"
        self.pipeline_summary_label.setText(
            f"순서: {ordered_text}\n활성 단계: {enabled_text}"
        )

    def _open_processing_steps_dialog(self) -> None:
        dialog = ProcessingStepsDialog(
            ordered_steps=self._processing_steps,
            enabled_steps=self._enabled_processing_steps,
            parent=self,
        )
        if dialog.exec():
            ordered, enabled = dialog.get_result()
            self._processing_steps = ordered
            self._enabled_processing_steps = enabled
            self._refresh_pipeline_summary()

    def _build_basic_group(self) -> QGroupBox:
        group = QGroupBox("기본")
        form = QFormLayout(group)
        self.name_edit = QLineEdit(self.profile.name)
        self.enabled_check = QCheckBox("활성")
        self.enabled_check.setChecked(self.profile.enabled)
        form.addRow("이름", self.name_edit)
        form.addRow("", self.enabled_check)
        return group

    def _build_mail_group(self) -> QGroupBox:
        group = QGroupBox("메일")
        root = QVBoxLayout(group)

        provider_row = QFormLayout()
        self.mail_provider_combo = QComboBox()
        self.mail_provider_combo.addItem("IMAP", "imap")
        self.mail_provider_combo.addItem("Microsoft Graph (Outlook 365 / New Outlook)", "graph")
        self.mail_provider_combo.addItem("Outlook 로컬 (MAPI)", "mapi")
        self.mail_provider_combo.addItem("Gmail (Google Workspace)", "gmail")
        idx = self.mail_provider_combo.findData(self.profile.mail.provider)
        self.mail_provider_combo.setCurrentIndex(max(0, idx))
        self.mail_provider_combo.currentIndexChanged.connect(self._on_provider_changed)
        provider_row.addRow("메일 방식", self.mail_provider_combo)
        root.addLayout(provider_row)

        self.mail_stack = QStackedWidget()
        self.mail_stack.addWidget(self._build_imap_page())
        self.mail_stack.addWidget(self._build_graph_page())
        self.mail_stack.addWidget(self._build_mapi_page())
        self.mail_stack.addWidget(self._build_gmail_page())
        root.addWidget(self.mail_stack)

        self.test_result = QLabel("")
        self.test_result.setWordWrap(True)
        root.addWidget(self.test_result)

        self._on_provider_changed()
        return group

    def _build_imap_page(self) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)

        self.server_edit = QLineEdit(self.profile.mail.server)
        self.port_spin = QSpinBox()
        self.port_spin.setRange(1, 65535)
        self.port_spin.setValue(self.profile.mail.port or 993)
        self.user_edit = QLineEdit(self.profile.mail.username)
        self.password_edit = QLineEdit("")
        self.password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.save_password_check = QCheckBox("비밀번호 저장")
        self.save_password_check.setChecked(self.profile.mail.save_password)
        self.ssl_check = QCheckBox("SSL/TLS")
        self.ssl_check.setChecked(self.profile.mail.use_ssl)

        self.test_btn = QPushButton("연결 테스트")
        self.test_btn.clicked.connect(self._test_connection)

        form.addRow("IMAP 서버", self.server_edit)
        form.addRow("포트", self.port_spin)
        form.addRow("계정", self.user_edit)
        form.addRow("비밀번호 (변경 시만 입력)", self.password_edit)
        form.addRow("", self.save_password_check)
        form.addRow("", self.ssl_check)
        form.addRow("", self.test_btn)

        hint = QLabel(
            "프리셋 없이 서버/포트/계정을 직접 입력할 수 있습니다. "
            "예: Gmail `imap.gmail.com:993`, 네이버웍스 `imap.worksmobile.com:993`."
        )
        hint.setWordWrap(True)
        form.addRow("", hint)
        return page

    def _build_graph_page(self) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)

        self.graph_tenant_edit = QLineEdit(self.profile.mail.oauth_tenant or "common")
        self.graph_tenant_edit.setPlaceholderText("common 또는 조직 테넌트 ID")
        self.graph_client_id_edit = QLineEdit(self.profile.mail.oauth_client_id or "")
        self.graph_client_id_edit.setPlaceholderText("(배포 기본값 사용 시 비워두세요)")

        self.graph_account_label = QLabel(self._graph_account_text())

        btn_row = QHBoxLayout()
        self.graph_login_btn = QPushButton("Microsoft 계정 로그인")
        self.graph_login_btn.clicked.connect(self._graph_login)
        self.graph_logout_btn = QPushButton("로그아웃")
        self.graph_logout_btn.clicked.connect(self._graph_logout)
        self.graph_test_btn = QPushButton("연결 테스트")
        self.graph_test_btn.clicked.connect(self._test_connection)
        btn_row.addWidget(self.graph_login_btn)
        btn_row.addWidget(self.graph_logout_btn)
        btn_row.addWidget(self.graph_test_btn)
        btn_row.addStretch(1)

        form.addRow("테넌트", self.graph_tenant_edit)
        form.addRow("Client ID 오버라이드", self.graph_client_id_edit)
        form.addRow("로그인 상태", self.graph_account_label)
        form.addRow("", btn_row)

        info = QLabel(
            "Device Code 방식으로 브라우저 로그인합니다. 읽기 전용(Mail.Read) 권한만 요청합니다. "
            "리프레시 토큰은 Windows DPAPI로 암호화되어 현재 사용자 계정에서만 복호화됩니다."
        )
        info.setWordWrap(True)
        form.addRow("", info)
        return page

    def _build_mapi_page(self) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)

        self.mapi_profile_edit = QLineEdit(self.profile.mail.mapi_profile_name or "")
        self.mapi_profile_edit.setPlaceholderText("(비우면 기본 Outlook 프로필)")

        store_row = QHBoxLayout()
        self.mapi_store_combo = QComboBox()
        self.mapi_store_combo.setEditable(True)
        if self.profile.mail.mapi_store_name:
            self.mapi_store_combo.addItem(self.profile.mail.mapi_store_name)
            self.mapi_store_combo.setCurrentText(self.profile.mail.mapi_store_name)
        self.mapi_store_combo.setPlaceholderText("(비우면 기본 스토어)")
        self.mapi_refresh_stores_btn = QPushButton("스토어 새로고침")
        self.mapi_refresh_stores_btn.clicked.connect(self._refresh_mapi_stores)
        store_row.addWidget(self.mapi_store_combo, 1)
        store_row.addWidget(self.mapi_refresh_stores_btn)

        self.mapi_folder_edit = QLineEdit(self.profile.mail.mapi_folder_path or "Inbox")
        self.mapi_folder_edit.setPlaceholderText("Inbox 또는 Inbox/영수증")

        self.mapi_test_btn = QPushButton("연결 테스트")
        self.mapi_test_btn.clicked.connect(self._test_connection)

        form.addRow("Outlook 프로필", self.mapi_profile_edit)
        form.addRow("스토어(계정)", store_row)
        form.addRow("폴더 경로", self.mapi_folder_edit)
        form.addRow("", self.mapi_test_btn)

        info = QLabel(
            "로컬에 설치된 Microsoft Outlook(Classic)을 MAPI로 호출합니다. "
            "Outlook이 실행 중이어야 하며, 현재 Windows 사용자 계정으로 로그인된 메일함만 읽습니다. "
            "New Outlook 환경은 Microsoft Graph 방식을 사용하세요."
        )
        info.setWordWrap(True)
        form.addRow("", info)
        return page

    def _refresh_mapi_stores(self) -> None:
        from app.core.mail.mapi_provider import MapiMailProvider

        self.profile.mail.mapi_profile_name = self.mapi_profile_edit.text().strip()
        try:
            provider = MapiMailProvider(self.profile.mail)
            stores = provider.list_stores()
        except Exception as exc:
            self.test_result.setText(f"❌ MAPI 스토어 조회 실패: {exc}")
            return
        current = self.mapi_store_combo.currentText().strip()
        self.mapi_store_combo.clear()
        for name in stores:
            self.mapi_store_combo.addItem(name)
        if current:
            self.mapi_store_combo.setCurrentText(current)
        self.test_result.setText(f"스토어 {len(stores)}개를 불러왔습니다.")

    def _graph_account_text(self) -> str:
        if self.profile.mail.oauth_account and self.profile.mail.oauth_token_cache_enc:
            return f"● 로그인됨 ({self.profile.mail.oauth_account})"
        return "● 로그인 필요"

    def _on_provider_changed(self) -> None:
        provider = self.mail_provider_combo.currentData() or "imap"
        if not hasattr(self, "mail_stack"):
            return
        index = {"imap": 0, "graph": 1, "mapi": 2, "gmail": 3}.get(provider, 0)
        self.mail_stack.setCurrentIndex(index)

    def _graph_login(self) -> None:
        from app.core.mail.graph_provider import GraphMailProvider
        from app.ui.oauth_device_code_dialog import OAuthDeviceCodeDialog

        # UI 값을 프로필에 먼저 반영해야 provider가 같은 MailConfig 인스턴스를
        # 참조하므로 로그인 결과(token cache, account)가 자연스럽게 반영된다.
        self.profile.mail.oauth_tenant = self.graph_tenant_edit.text().strip() or "common"
        self.profile.mail.oauth_client_id = self.graph_client_id_edit.text().strip()

        try:
            provider = GraphMailProvider(self.profile.mail)
        except Exception as exc:
            self.test_result.setText(f"❌ Graph 공급자 초기화 실패: {exc}")
            return

        dialog = OAuthDeviceCodeDialog(provider, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.graph_account_label.setText(self._graph_account_text())
            account = self.profile.mail.oauth_account or "(계정 정보 없음)"
            self.test_result.setText(f"✅ Microsoft 365 로그인 완료: {account}")
        else:
            self.test_result.setText("로그인이 취소되었거나 실패했습니다.")

    def _graph_logout(self) -> None:
        self.profile.mail.oauth_account = ""
        self.profile.mail.oauth_token_cache_enc = ""
        self.graph_account_label.setText(self._graph_account_text())
        self.test_result.setText("Microsoft 365 로그아웃되었습니다.")

    def _build_gmail_page(self) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)

        self.gmail_client_id_edit = QLineEdit(self.profile.mail.oauth_client_id or "")
        self.gmail_client_id_edit.setPlaceholderText("(배포 기본값 사용 시 비워두세요)")
        self.gmail_client_secret_edit = QLineEdit(self.profile.mail.oauth_client_secret or "")
        self.gmail_client_secret_edit.setPlaceholderText("(배포 기본값 사용 시 비워두세요)")
        self.gmail_client_secret_edit.setEchoMode(QLineEdit.EchoMode.Password)

        self.gmail_account_label = QLabel(self._gmail_account_text())

        btn_row = QHBoxLayout()
        self.gmail_login_btn = QPushButton("Google 계정 로그인")
        self.gmail_login_btn.clicked.connect(self._gmail_login)
        self.gmail_logout_btn = QPushButton("로그아웃")
        self.gmail_logout_btn.clicked.connect(self._gmail_logout)
        self.gmail_test_btn = QPushButton("연결 테스트")
        self.gmail_test_btn.clicked.connect(self._test_connection)
        btn_row.addWidget(self.gmail_login_btn)
        btn_row.addWidget(self.gmail_logout_btn)
        btn_row.addWidget(self.gmail_test_btn)
        btn_row.addStretch(1)

        form.addRow("Client ID 오버라이드", self.gmail_client_id_edit)
        form.addRow("Client Secret 오버라이드", self.gmail_client_secret_edit)
        form.addRow("로그인 상태", self.gmail_account_label)
        form.addRow("", btn_row)

        info = QLabel(
            "Loopback 방식(127.0.0.1:임의포트)으로 브라우저 로그인합니다. 읽기 전용(gmail.readonly) 권한만 요청합니다. "
            "Refresh token은 Windows DPAPI로 암호화되어 현재 사용자 계정에서만 복호화됩니다."
        )
        info.setWordWrap(True)
        form.addRow("", info)
        return page

    def _gmail_account_text(self) -> str:
        if self.profile.mail.oauth_account and self.profile.mail.oauth_token_cache_enc:
            return f"● 로그인됨 ({self.profile.mail.oauth_account})"
        return "● 로그인 필요"

    def _gmail_login(self) -> None:
        from app.core.mail.gmail_provider import GmailMailProvider
        from app.ui.oauth_loopback_dialog import OAuthLoopbackDialog

        self.profile.mail.oauth_client_id = self.gmail_client_id_edit.text().strip()
        self.profile.mail.oauth_client_secret = self.gmail_client_secret_edit.text().strip()

        try:
            provider = GmailMailProvider(self.profile.mail)
        except Exception as exc:
            self.test_result.setText(f"❌ Gmail 공급자 초기화 실패: {exc}")
            return

        dialog = OAuthLoopbackDialog(provider, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.gmail_account_label.setText(self._gmail_account_text())
            account = self.profile.mail.oauth_account or "(계정 정보 없음)"
            self.test_result.setText(f"✅ Google 로그인 완료: {account}")
        else:
            self.test_result.setText("로그인이 취소되었거나 실패했습니다.")

    def _gmail_logout(self) -> None:
        self.profile.mail.oauth_account = ""
        self.profile.mail.oauth_token_cache_enc = ""
        self.gmail_account_label.setText(self._gmail_account_text())
        self.test_result.setText("Google 로그아웃되었습니다.")

    def _build_filter_group(self) -> QGroupBox:
        group = QGroupBox("메일 필터 (AND)")
        form = QFormLayout(group)

        self.subject_edit = QLineEdit(", ".join(self.profile.filter.subject_keywords))
        self.from_edit = QLineEdit(self.profile.filter.from_address)
        self.date_mode_combo = QComboBox()
        self.date_mode_combo.addItem("오늘", "today")
        self.date_mode_combo.addItem("어제", "yesterday")
        self.date_mode_combo.addItem("지정 1일", "specific")
        self.date_mode_combo.addItem("지정 기간", "range")
        date_mode_idx = self.date_mode_combo.findData(self.profile.filter.date_mode)
        self.date_mode_combo.setCurrentIndex(max(0, date_mode_idx))
        self.date_mode_combo.currentIndexChanged.connect(self._sync_ui_state)
        specific_date = self._parse_qdate(self.profile.filter.specific_date)
        self.specific_date_edit = QDateEdit(specific_date)
        self.specific_date_edit.setCalendarPopup(True)
        range_start = self._parse_qdate(
            self.profile.filter.range_start_date or self.profile.filter.specific_date
        )
        range_end = self._parse_qdate(
            self.profile.filter.range_end_date or self.profile.filter.specific_date
        )
        self.range_start_date_edit = QDateEdit(range_start)
        self.range_start_date_edit.setCalendarPopup(True)
        self.range_end_date_edit = QDateEdit(range_end)
        self.range_end_date_edit.setCalendarPopup(True)
        self.full_day_check = QCheckBox("하루 전체 처리 (00:00~23:59)")
        self.full_day_check.setChecked(self.profile.filter.full_day)
        self.full_day_check.stateChanged.connect(self._sync_ui_state)
        self.time_start_edit = QTimeEdit(self._parse_time(self.profile.filter.time_start))
        self.time_end_edit = QTimeEdit(self._parse_time(self.profile.filter.time_end))
        self.time_start_edit.setDisplayFormat("HH:mm")
        self.time_end_edit.setDisplayFormat("HH:mm")

        time_row = QHBoxLayout()
        time_row.addWidget(self.time_start_edit)
        time_row.addWidget(QLabel("~"))
        time_row.addWidget(self.time_end_edit)

        self.pattern_edit = QLineEdit(self.profile.filter.attachment_pattern)
        self.poll_spin = QSpinBox()
        self.poll_spin.setRange(1, 120)
        self.poll_spin.setValue(self.profile.filter.poll_interval_minutes)

        self.specific_date_label = QLabel("지정 날짜(1일)")
        self.range_start_date_label = QLabel("기간 시작")
        self.range_end_date_label = QLabel("기간 종료")

        form.addRow("제목 키워드(쉼표)", self.subject_edit)
        form.addRow("발신자", self.from_edit)
        form.addRow("검색 날짜", self.date_mode_combo)
        form.addRow(self.specific_date_label, self.specific_date_edit)
        form.addRow(self.range_start_date_label, self.range_start_date_edit)
        form.addRow(self.range_end_date_label, self.range_end_date_edit)
        form.addRow("", self.full_day_check)
        form.addRow("시간대", time_row)
        form.addRow("첨부파일 패턴", self.pattern_edit)
        form.addRow("폴링 간격(분)", self.poll_spin)
        return group

    def _build_path_group(self) -> QGroupBox:
        group = QGroupBox("폴더")
        grid = QGridLayout(group)

        self.download_edit = QLineEdit(self.profile.paths.download_folder)
        self.output_edit = QLineEdit(self.profile.paths.output_folder)
        self.use_download_template_check = QCheckBox("수신 파일명 템플릿 사용")
        self.use_download_template_check.setChecked(
            self.profile.paths.use_download_filename_template
        )
        self.download_template_edit = QLineEdit(self.profile.paths.download_filename_template)
        self.use_output_template_check = QCheckBox("완료 파일명 템플릿 사용")
        self.use_output_template_check.setChecked(
            self.profile.paths.use_output_filename_template
        )
        self.output_template_edit = QLineEdit(self.profile.paths.output_filename_template)
        self.template_help_btn = QPushButton("템플릿 도움말")
        self.template_help_btn.clicked.connect(self._show_filename_template_help)
        self.use_download_template_check.stateChanged.connect(self._sync_ui_state)
        self.use_output_template_check.stateChanged.connect(self._sync_ui_state)

        download_btn = QPushButton("찾아보기")
        output_btn = QPushButton("찾아보기")
        download_btn.clicked.connect(lambda: self._choose_folder(self.download_edit))
        output_btn.clicked.connect(lambda: self._choose_folder(self.output_edit))

        self.download_status = QLabel(self._folder_status(self.profile.paths.download_folder))
        self.output_status = QLabel(self._folder_status(self.profile.paths.output_folder))
        self.download_edit.textChanged.connect(
            lambda t: self.download_status.setText(self._folder_status(t))
        )
        self.output_edit.textChanged.connect(
            lambda t: self.output_status.setText(self._folder_status(t))
        )

        grid.addWidget(QLabel("수신 폴더"), 0, 0)
        grid.addWidget(self.download_edit, 0, 1)
        grid.addWidget(download_btn, 0, 2)
        grid.addWidget(self.download_status, 1, 1, 1, 2)
        grid.addWidget(QLabel("완료 폴더"), 2, 0)
        grid.addWidget(self.output_edit, 2, 1)
        grid.addWidget(output_btn, 2, 2)
        grid.addWidget(self.output_status, 3, 1, 1, 2)
        grid.addWidget(self.use_download_template_check, 4, 0)
        grid.addWidget(self.download_template_edit, 4, 1, 1, 2)
        grid.addWidget(self.use_output_template_check, 5, 0)
        grid.addWidget(self.output_template_edit, 5, 1, 1, 2)
        grid.addWidget(self.template_help_btn, 6, 1, 1, 2, Qt.AlignmentFlag.AlignLeft)
        return group

    def _show_filename_template_help(self) -> None:
        QMessageBox.information(
            self,
            "파일명 템플릿 도움말",
            "\n".join(
                [
                    "파일명 템플릿은 체크된 항목에만 적용됩니다.",
                    "",
                    "사용 가능한 키:",
                    "- {date}: YYYY-MM-DD (예: 2026-04-17)",
                    "- {subject}: 메일 제목(파일명 안전 문자로 정리)",
                    "- {original}: 첨부 원본 파일명(.pdf 제외)",
                    "- {yyyymmdd}: YYYYMMDD (예: 20260417)",
                    "- {mmdd}: MMDD (예: 0417)",
                    "- {yyyy}: YYYY",
                    "- {mm}: MM",
                    "- {dd}: DD",
                    "",
                    "작성 예시:",
                    "- {date}_{subject}_{original}",
                    "- {yyyymmdd}_{original}",
                    "- {subject}_{mmdd}",
                    "- 수신파일_{mmdd}  → 수신파일_0417.pdf",
                    "",
                    "고정 문자열 사용:",
                    "- 중괄호 {} 밖의 텍스트는 그대로 파일명에 들어갑니다.",
                    "- 예: 수신파일_{mmdd}, 완료본_{yyyymmdd}_{subject}",
                    "",
                    "주의:",
                    "- .pdf 확장자는 자동으로 붙습니다.",
                    "- 잘못된 키를 쓰면 기본 형식({date}_{subject}_{original})이 사용됩니다.",
                ]
            ),
        )

    @staticmethod
    def _folder_status(path: str) -> str:
        if not path or not path.strip():
            return ""
        if os.path.isdir(path.strip()):
            return "✅ 폴더 존재"
        return "⚠️ 폴더 없음 (저장 시 자동 생성)"

    def _build_stamp_group(self) -> QGroupBox:
        group = QGroupBox("도장 / 도장방")
        form = QFormLayout(group)

        self.stamp_type_combo = QComboBox()
        self.stamp_type_combo.addItem("단일 도장", "stamp")
        self.stamp_type_combo.addItem("도장방", "stamp_block")
        self.stamp_type_combo.setCurrentIndex(0 if self.profile.stamp.type == "stamp" else 1)

        self.image_edit = QLineEdit(self.profile.stamp.image_path)
        image_btn = QPushButton("찾아보기")
        image_btn.clicked.connect(self._choose_image)
        image_row = QHBoxLayout()
        image_row.addWidget(self.image_edit)
        image_row.addWidget(image_btn)

        self.apply_to_combo = QComboBox()
        self.apply_to_combo.addItem("첫 페이지", "first_page")
        self.apply_to_combo.addItem("마지막 페이지", "last_page")
        self.apply_to_combo.addItem("모든 페이지", "all_pages")
        idx = self.apply_to_combo.findData(self.profile.stamp.apply_to)
        self.apply_to_combo.setCurrentIndex(max(0, idx))

        self.position_mode_combo = QComboBox()
        self.position_mode_combo.addItem("프리셋", "preset")
        self.position_mode_combo.addItem("커스텀", "custom")
        mode_idx = self.position_mode_combo.findData(self.profile.stamp.position_mode)
        self.position_mode_combo.setCurrentIndex(max(0, mode_idx))
        self.position_mode_combo.currentIndexChanged.connect(self._sync_ui_state)

        self.preset_combo = QComboBox()
        for key in self.profile.stamp.PRESET_POSITIONS.keys():
            self.preset_combo.addItem(key, key)
        preset_idx = self.preset_combo.findData(self.profile.stamp.position_preset)
        self.preset_combo.setCurrentIndex(max(0, preset_idx))

        self.x_spin = QDoubleSpinBox()
        self.x_spin.setRange(0.0, 100.0)
        self.x_spin.setDecimals(1)
        self.x_spin.setValue(self.profile.stamp.position_x_percent)

        self.y_spin = QDoubleSpinBox()
        self.y_spin.setRange(0.0, 100.0)
        self.y_spin.setDecimals(1)
        self.y_spin.setValue(self.profile.stamp.position_y_percent)

        self.scale_spin = QSpinBox()
        self.scale_spin.setRange(10, 200)
        self.scale_spin.setValue(self.profile.stamp.scale_percent)
        self.preview_btn = QPushButton("미리보기/배치")
        self.preview_btn.clicked.connect(self._open_stamp_preview)

        xy_row = QHBoxLayout()
        xy_row.addWidget(QLabel("X"))
        xy_row.addWidget(self.x_spin)
        xy_row.addWidget(QLabel("Y"))
        xy_row.addWidget(self.y_spin)

        form.addRow("유형", self.stamp_type_combo)
        form.addRow("이미지", image_row)
        form.addRow("적용 범위", self.apply_to_combo)
        form.addRow("위치 모드", self.position_mode_combo)
        form.addRow("프리셋", self.preset_combo)
        form.addRow("커스텀 좌표(%)", xy_row)
        form.addRow("크기(%)", self.scale_spin)
        form.addRow("", self.preview_btn)
        return group

    def _build_print_group(self) -> QGroupBox:
        group = QGroupBox("인쇄")
        form = QFormLayout(group)

        self.print_mode_combo = QComboBox()
        self.print_mode_combo.addItem("기본 자동출력", "auto")
        self.print_mode_combo.addItem("상세 설정", "advanced")
        mode_idx = self.print_mode_combo.findData(self.profile.print_config.mode)
        self.print_mode_combo.setCurrentIndex(max(0, mode_idx))
        self.print_mode_combo.currentIndexChanged.connect(self._sync_ui_state)

        self.printer_combo = QComboBox()
        printers = get_available_printers()
        if not printers:
            self.printer_combo.addItem("프린터 목록을 불러올 수 없음")
        else:
            for printer in printers:
                self.printer_combo.addItem(printer)

        configured_printer = self.profile.print_config.printer_name
        if configured_printer:
            if self.printer_combo.findText(configured_printer) == -1:
                self.printer_combo.addItem(configured_printer)
            self.printer_combo.setCurrentText(configured_printer)

        self.copies_spin = QSpinBox()
        self.copies_spin.setRange(1, 99)
        self.copies_spin.setValue(self.profile.print_config.copies)

        self.duplex_check = QCheckBox("양면 인쇄")
        self.duplex_check.setChecked(self.profile.print_config.duplex)

        form.addRow("모드", self.print_mode_combo)
        form.addRow("프린터", self.printer_combo)
        form.addRow("매수", self.copies_spin)
        form.addRow("", self.duplex_check)
        return group

    def _sync_ui_state(self) -> None:
        is_preset = self.position_mode_combo.currentData() == "preset"
        self.preset_combo.setEnabled(is_preset)
        self.x_spin.setEnabled(not is_preset)
        self.y_spin.setEnabled(not is_preset)

        is_advanced = self.print_mode_combo.currentData() == "advanced"
        self.printer_combo.setEnabled(is_advanced)
        self.copies_spin.setEnabled(is_advanced)
        self.duplex_check.setEnabled(is_advanced)

        mode = self.date_mode_combo.currentData()
        is_specific = mode == "specific"
        is_range = mode == "range"
        self.specific_date_label.setVisible(is_specific)
        self.specific_date_edit.setVisible(is_specific)
        self.range_start_date_label.setVisible(is_range)
        self.range_start_date_edit.setVisible(is_range)
        self.range_end_date_label.setVisible(is_range)
        self.range_end_date_edit.setVisible(is_range)
        use_time = not self.full_day_check.isChecked()
        self.time_start_edit.setEnabled(use_time)
        self.time_end_edit.setEnabled(use_time)
        self.download_template_edit.setEnabled(self.use_download_template_check.isChecked())
        self.output_template_edit.setEnabled(self.use_output_template_check.isChecked())

    def _test_connection(self) -> None:
        provider_id = self.mail_provider_combo.currentData() or "imap"
        if provider_id == "graph":
            self._test_graph_connection()
        elif provider_id == "mapi":
            self._test_mapi_connection()
        elif provider_id == "gmail":
            self._test_gmail_connection()
        else:
            self._test_imap_connection()

    def _test_gmail_connection(self) -> None:
        from app.core.mail.gmail_provider import GmailMailProvider

        self.profile.mail.oauth_client_id = self.gmail_client_id_edit.text().strip()
        self.profile.mail.oauth_client_secret = self.gmail_client_secret_edit.text().strip()
        try:
            provider = GmailMailProvider(self.profile.mail)
            ok, msg = provider.test_connection()
        except Exception as exc:
            ok, msg = False, str(exc)
        self.test_result.setText(("✅ " if ok else "❌ ") + msg)

    def _test_mapi_connection(self) -> None:
        from app.core.mail.mapi_provider import MapiMailProvider

        self.profile.mail.mapi_profile_name = self.mapi_profile_edit.text().strip()
        self.profile.mail.mapi_store_name = self.mapi_store_combo.currentText().strip()
        self.profile.mail.mapi_folder_path = (
            self.mapi_folder_edit.text().strip() or "Inbox"
        )
        try:
            provider = MapiMailProvider(self.profile.mail)
            ok, msg = provider.test_connection()
        except Exception as exc:
            ok, msg = False, str(exc)
        self.test_result.setText(("✅ " if ok else "❌ ") + msg)

    def _test_imap_connection(self) -> None:
        password = self._get_test_password()
        if not password:
            self.test_result.setText("❌ 비밀번호를 입력하거나 저장된 비밀번호를 사용하세요.")
            return
        ok, msg = test_connection_plain(
            server=self.server_edit.text().strip(),
            port=self.port_spin.value(),
            username=self.user_edit.text().strip(),
            password=password,
            use_ssl=self.ssl_check.isChecked(),
        )
        self.test_result.setText(("✅ " if ok else "❌ ") + msg)

    def _test_graph_connection(self) -> None:
        from app.core.mail.graph_provider import GraphMailProvider

        self.profile.mail.oauth_tenant = self.graph_tenant_edit.text().strip() or "common"
        self.profile.mail.oauth_client_id = self.graph_client_id_edit.text().strip()
        try:
            provider = GraphMailProvider(self.profile.mail)
            ok, msg = provider.test_connection()
        except Exception as exc:
            ok, msg = False, str(exc)
        self.test_result.setText(("✅ " if ok else "❌ ") + msg)

    def _choose_folder(self, target_edit: QLineEdit) -> None:
        folder = QFileDialog.getExistingDirectory(self, "폴더 선택", target_edit.text().strip() or "")
        if folder:
            target_edit.setText(folder)

    def _choose_image(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "도장/도장방 이미지 선택",
            self.image_edit.text().strip() or "",
            "PNG Files (*.png);;All Files (*.*)",
        )
        if path:
            self.image_edit.setText(path)

    def apply(self) -> None:
        self.profile.name = self.name_edit.text().strip() or "새 프로필"
        self.profile.enabled = self.enabled_check.isChecked()

        provider_id = self.mail_provider_combo.currentData() or "imap"
        self.profile.mail.provider = provider_id

        if provider_id == "imap":
            self.profile.mail.server = self.server_edit.text().strip()
            self.profile.mail.port = self.port_spin.value()
            self.profile.mail.username = self.user_edit.text().strip()
            self.profile.mail.save_password = self.save_password_check.isChecked()
            if self.profile.mail.save_password:
                if self.password_edit.text().strip():
                    self.profile.mail.encrypted_password = encrypt_password(self.password_edit.text().strip())
            else:
                self.profile.mail.encrypted_password = ""
            self.profile.mail.use_ssl = self.ssl_check.isChecked()
        elif provider_id == "graph":
            self.profile.mail.oauth_tenant = self.graph_tenant_edit.text().strip() or "common"
            self.profile.mail.oauth_client_id = self.graph_client_id_edit.text().strip()
            # oauth_account / oauth_token_cache_enc는 로그인/로그아웃 시 이미 반영됨
        elif provider_id == "mapi":
            self.profile.mail.mapi_profile_name = self.mapi_profile_edit.text().strip()
            self.profile.mail.mapi_store_name = self.mapi_store_combo.currentText().strip()
            self.profile.mail.mapi_folder_path = (
                self.mapi_folder_edit.text().strip() or "Inbox"
            )
        elif provider_id == "gmail":
            self.profile.mail.oauth_client_id = self.gmail_client_id_edit.text().strip()
            self.profile.mail.oauth_client_secret = self.gmail_client_secret_edit.text().strip()
            # oauth_account / oauth_token_cache_enc는 로그인/로그아웃 시 이미 반영됨

        keywords = [s.strip() for s in self.subject_edit.text().split(",") if s.strip()]
        self.profile.filter.subject_keywords = keywords
        self.profile.filter.from_address = self.from_edit.text().strip()
        self.profile.filter.date_mode = self.date_mode_combo.currentData()
        self.profile.filter.specific_date = self.specific_date_edit.date().toString("yyyy-MM-dd")
        self.profile.filter.range_start_date = self.range_start_date_edit.date().toString("yyyy-MM-dd")
        self.profile.filter.range_end_date = self.range_end_date_edit.date().toString("yyyy-MM-dd")
        self.profile.filter.full_day = self.full_day_check.isChecked()
        self.profile.filter.time_start = self.time_start_edit.time().toString("HH:mm")
        self.profile.filter.time_end = self.time_end_edit.time().toString("HH:mm")
        self.profile.filter.attachment_pattern = self.pattern_edit.text().strip() or "*.pdf"
        self.profile.filter.poll_interval_minutes = self.poll_spin.value()

        self.profile.paths.download_folder = self.download_edit.text().strip()
        self.profile.paths.output_folder = self.output_edit.text().strip()
        self.profile.paths.use_download_filename_template = self.use_download_template_check.isChecked()
        self.profile.paths.download_filename_template = (
            self.download_template_edit.text().strip() or "{date}_{subject}_{original}"
        )
        self.profile.paths.use_output_filename_template = self.use_output_template_check.isChecked()
        self.profile.paths.output_filename_template = (
            self.output_template_edit.text().strip() or "{date}_{subject}_{original}"
        )

        for label, folder in [
            ("수신 폴더", self.profile.paths.download_folder),
            ("완료 폴더", self.profile.paths.output_folder),
        ]:
            if folder and not os.path.isdir(folder):
                try:
                    os.makedirs(folder, exist_ok=True)
                except OSError as exc:
                    QMessageBox.warning(self, "폴더 생성 실패", f"{label} '{folder}' 생성 실패:\n{exc}")

        self.profile.stamp.type = self.stamp_type_combo.currentData()
        self.profile.stamp.image_path = self.image_edit.text().strip()
        self.profile.stamp.apply_to = self.apply_to_combo.currentData()
        self.profile.stamp.position_mode = self.position_mode_combo.currentData()
        self.profile.stamp.position_preset = self.preset_combo.currentData()
        self.profile.stamp.position_x_percent = self.x_spin.value()
        self.profile.stamp.position_y_percent = self.y_spin.value()
        self.profile.stamp.scale_percent = self.scale_spin.value()

        self.profile.processing_steps = self._processing_steps.copy()
        self.profile.enabled_processing_steps = self._enabled_processing_steps.copy()

        self.profile.print_config.mode = self.print_mode_combo.currentData()
        printer_text = self.printer_combo.currentText().strip()
        self.profile.print_config.printer_name = printer_text or None
        self.profile.print_config.copies = self.copies_spin.value()
        self.profile.print_config.duplex = self.duplex_check.isChecked()

    def _open_stamp_preview(self) -> None:
        image_path = self.image_edit.text().strip()
        if not image_path:
            QMessageBox.information(self, "MPSEP", "먼저 도장/도장방 이미지를 선택하세요.")
            return

        temp_config = replace(self.profile.stamp)
        temp_config.type = self.stamp_type_combo.currentData()
        temp_config.image_path = image_path
        temp_config.apply_to = self.apply_to_combo.currentData()
        temp_config.position_mode = self.position_mode_combo.currentData()
        temp_config.position_preset = self.preset_combo.currentData()
        temp_config.position_x_percent = self.x_spin.value()
        temp_config.position_y_percent = self.y_spin.value()
        temp_config.scale_percent = self.scale_spin.value()

        dialog = StampPreviewDialog(temp_config, self)
        if dialog.exec():
            cfg = dialog.result_config
            self.position_mode_combo.setCurrentIndex(max(0, self.position_mode_combo.findData(cfg.position_mode)))
            self.preset_combo.setCurrentIndex(max(0, self.preset_combo.findData(cfg.position_preset)))
            self.x_spin.setValue(cfg.position_x_percent)
            self.y_spin.setValue(cfg.position_y_percent)
            self.scale_spin.setValue(cfg.scale_percent)

    def _get_test_password(self) -> str:
        plain = self.password_edit.text().strip()
        if plain:
            return plain
        if self.save_password_check.isChecked() and self.profile.mail.encrypted_password:
            try:
                return decrypt_password(self.profile.mail.encrypted_password)
            except Exception:
                return ""
        return ""

    @staticmethod
    def _parse_time(value: str) -> QTime:
        parsed = QTime.fromString(value, "HH:mm")
        if parsed.isValid():
            return parsed
        return QTime(9, 0)

    @staticmethod
    def _parse_qdate(value: str) -> QDate:
        parsed = QDate.fromString(value, "yyyy-MM-dd")
        if parsed.isValid():
            return parsed
        return QDate.currentDate()
