from __future__ import annotations

import os

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QWidget, QVBoxLayout, QTableWidget, QTableWidgetItem, QMenu

from app.models.history import HistoryItem
from app.utils.file_utils import open_folder_in_explorer


class HistoryWidget(QWidget):
    retry_requested = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._items: list[HistoryItem] = []

        layout = QVBoxLayout(self)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["시간", "프로필", "파일", "상태"])
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_context_menu)
        self.table.horizontalHeader().setStretchLastSection(True)
        # 더블클릭 → 완료 폴더 열기
        self.table.cellDoubleClicked.connect(self._on_double_click)
        layout.addWidget(self.table)

    def set_items(self, items: list[HistoryItem]) -> None:
        self._items = items
        self.table.setRowCount(len(items))

        for row, item in enumerate(items):
            self.table.setItem(row, 0, QTableWidgetItem(item.display_time))
            self.table.setItem(row, 1, QTableWidgetItem(item.profile_name))
            file_disp = item.filename
            if file_disp == "새 문서 없음":
                status_text = f"ℹ️ {item.display_status}"
            else:
                status_text = f"{item.status_icon} {item.display_status}"
            
            self.table.setItem(row, 2, QTableWidgetItem(file_disp))
            self.table.setItem(row, 3, QTableWidgetItem(status_text))

    def _on_double_click(self, row: int, _col: int) -> None:
        """더블클릭 시 해당 처리 파일이 위치한 폴더를 탐색기로 엽니다."""
        if row < 0 or row >= len(self._items):
            return
        item = self._items[row]
        folder = self._resolve_folder(item)
        if folder:
            open_folder_in_explorer(folder)

    def _resolve_folder(self, item: HistoryItem) -> str:
        """히스토리 항목에서 폴더 경로를 추출합니다.

        HistoryItem에 output_path 필드가 있으면 그 상위 폴더를,
        없으면 filename에서 상위 디렉터리를 시도합니다.
        """
        # output_path 속성이 있는 경우 (확장 가능)
        if hasattr(item, "output_path") and item.output_path:
            folder = os.path.dirname(item.output_path)
            if os.path.isdir(folder):
                return folder

        # filename이 절대경로면 상위 폴더 사용
        if item.filename and os.path.isabs(item.filename):
            folder = os.path.dirname(item.filename)
            if os.path.isdir(folder):
                return folder

        return ""

    def _show_context_menu(self, pos) -> None:
        row = self.table.rowAt(pos.y())
        if row < 0 or row >= len(self._items):
            return

        item = self._items[row]
        menu = QMenu(self)

        # 폴더 열기 — 항상 표시
        folder = self._resolve_folder(item)
        if folder:
            open_action = menu.addAction("📂 폴더 열기")
            open_action.triggered.connect(lambda: open_folder_in_explorer(folder))

        if item.is_failed:
            retry_action = menu.addAction("🔄 재시도")
            retry_action.triggered.connect(lambda: self.retry_requested.emit(item))

        if not menu.isEmpty():
            menu.exec(self.table.viewport().mapToGlobal(pos))

