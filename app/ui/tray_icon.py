from __future__ import annotations

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtGui import QAction, QIcon
from PyQt6.QtWidgets import QMenu, QSystemTrayIcon


class MpsepTrayIcon(QSystemTrayIcon):
    open_requested = pyqtSignal()
    run_all_requested = pyqtSignal()
    settings_requested = pyqtSignal()
    quit_requested = pyqtSignal()

    def __init__(self, icon: QIcon, parent=None):
        super().__init__(icon, parent)
        menu = QMenu()

        open_action = QAction("열기", self)
        run_action = QAction("지금 실행", self)
        settings_action = QAction("설정", self)
        quit_action = QAction("종료", self)

        open_action.triggered.connect(self.open_requested.emit)
        run_action.triggered.connect(self.run_all_requested.emit)
        settings_action.triggered.connect(self.settings_requested.emit)
        quit_action.triggered.connect(self.quit_requested.emit)

        menu.addAction(open_action)
        menu.addAction(run_action)
        menu.addAction(settings_action)
        menu.addSeparator()
        menu.addAction(quit_action)

        self.setContextMenu(menu)
        self.activated.connect(self._on_activated)

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.open_requested.emit()
