import os
from typing import Optional

from PyQt6.QtCore import Qt, QTimer, QPropertyAnimation, pyqtSlot, pyqtSignal, QPoint, QObject
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QApplication,
    QGraphicsDropShadowEffect,
    QFrame,
    QPushButton,
)

from app.utils.file_utils import open_folder_in_explorer


_global_manager: Optional["ToastManager"] = None


def get_toast_manager() -> Optional["ToastManager"]:
    """Return the process-wide ToastManager registered in main()."""
    return _global_manager


def set_toast_manager(manager: "ToastManager") -> None:
    global _global_manager
    _global_manager = manager


class ToastWidget(QWidget):
    # signals
    closed = pyqtSignal(object)  # Emits self when closed

    def __init__(self, title: str, message: str, alert_type: str, launch_folder: str = ""):
        super().__init__()
        self.launch_folder = launch_folder

        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)

        self.setFixedSize(290, 70)
        self.setStyleSheet("background: transparent;")

        # Main frame
        self._frame = QFrame(self)
        self._frame.setGeometry(0, 0, 290, 70)
        self._frame.setStyleSheet(
            """
            QFrame {
                background-color: #2a2a2a;
                border: 1px solid #4a4a4a;
                border-radius: 6px;
            }
            QLabel#toastTitle {
                font-weight: bold;
                font-size: 14px;
                color: #ffffff;
                border: none;
                background: transparent;
            }
            QLabel#toastMessage {
                font-size: 12px;
                color: #e0e0e0;
                border: none;
                background: transparent;
            }
            """
        )

        layout = QVBoxLayout(self._frame)
        layout.setContentsMargins(15, 10, 15, 10)
        layout.setSpacing(4)

        # Title row
        title_layout = QHBoxLayout()
        icon_label = QLabel()
        if alert_type == "success":
            icon_label.setText("✅")
        elif alert_type == "error":
            icon_label.setText("❌")
        else:
            icon_label.setText("ℹ️")
        icon_label.setStyleSheet("border: none; background: transparent;")
        
        title_label = QLabel(title)
        title_label.setObjectName("toastTitle")
        
        title_layout.addWidget(icon_label)
        title_layout.addWidget(title_label)
        title_layout.addStretch()
        
        layout.addLayout(title_layout)

        # Message
        msg_label = QLabel(message)
        msg_label.setObjectName("toastMessage")
        msg_label.setWordWrap(True)
        layout.addWidget(msg_label)
        layout.addStretch()

        # Animation setup
        self._anim = QPropertyAnimation(self, b"pos")
        self._anim.setDuration(400)
        
        # Auto-hide timer
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._slide_out)
        self._closing = False

    def mousePressEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton:
            if self.launch_folder and os.path.exists(self.launch_folder):
                open_folder_in_explorer(self.launch_folder)
            self._slide_out()

    def show_toast(self, target_pos: QPoint, start_pos: QPoint):
        self.move(start_pos)
        self.show()
        
        self._anim.setStartValue(start_pos)
        self._anim.setEndValue(target_pos)
        self._anim.start()
        
        self._timer.start(5000)

    def _slide_out(self):
        if self._closing:
            return
        self._closing = True
        end_pos = QPoint(self.pos().x(), self.pos().y() + 100)
        
        self._anim.stop()
        self._anim.setStartValue(self.pos())
        self._anim.setEndValue(end_pos)
        self._anim.finished.connect(self._on_close)
        self._anim.start()

    def _on_close(self):
        self.closed.emit(self)
        self.close()

class ToastManager(QObject):
    """Stacks toast notifications in the bottom-right corner.

    Tracks both :class:`ToastWidget` (plain info/success/error) and
    :class:`UpdateActionToast` (with install/close buttons) in a single stack
    so they never overlap — each new toast pushes the others up by its height.
    """

    _STACK_MARGIN_RIGHT = 10
    _STACK_MARGIN_BOTTOM = 10
    _STACK_GAP = 8

    def __init__(self, parent=None):
        super().__init__(parent)
        self._toasts: list[QWidget] = []

        # Connect to global notifier signals
        from app.core.notifier import signals
        signals.show_toast.connect(self._on_show_toast)

    @pyqtSlot(str, str, str, str)
    def _on_show_toast(self, title: str, message: str, alert_type: str, launch_folder: str):
        toast = ToastWidget(title, message, alert_type, launch_folder)
        toast.closed.connect(self._on_toast_closed)
        self._toasts.append(toast)
        self._reposition_toasts()

    def show_update_action_toast(self, latest_version: str, notes: str = "") -> "UpdateActionToast":
        """Create an update-action toast and place it in the shared stack."""
        toast = UpdateActionToast(latest_version, notes)
        toast.closed.connect(self._on_toast_closed)
        self._toasts.append(toast)
        self._reposition_toasts()
        return toast

    def _reposition_toasts(self):
        screen_full = QApplication.primaryScreen().geometry()
        screen_avail = QApplication.primaryScreen().availableGeometry()

        # Bottom-up stack: iterate newest-first, placing each above the prior.
        current_bottom = screen_avail.bottom() - self._STACK_MARGIN_BOTTOM
        start_y = screen_full.bottom()  # off-screen origin for slide-in

        for t in reversed(self._toasts):
            if getattr(t, "_closing", False):
                continue
            width = t.width()
            height = t.height()
            x = screen_avail.right() - width - self._STACK_MARGIN_RIGHT
            target_y = current_bottom - height
            target_pos = QPoint(x, target_y)
            if not t.isVisible():
                if isinstance(t, UpdateActionToast):
                    t.show_at(target_pos, QPoint(x, start_y))
                else:
                    t.show_toast(target_pos, QPoint(x, start_y))
            else:
                t._anim.stop()
                t._anim.setStartValue(t.pos())
                t._anim.setEndValue(target_pos)
                t._anim.start()

            current_bottom = target_y - self._STACK_GAP

    def _on_toast_closed(self, toast: QWidget):
        if toast in self._toasts:
            self._toasts.remove(toast)
        self._reposition_toasts()


class UpdateActionToast(QWidget):
    install_clicked = pyqtSignal()
    closed = pyqtSignal(object)

    def __init__(self, latest_version: str, notes: str = ""):
        super().__init__()
        self._closing = False
        self._anim = QPropertyAnimation(self, b"pos")
        self._anim.setDuration(300)

        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFixedSize(360, 124)
        self.setStyleSheet("background: transparent;")

        frame = QFrame(self)
        frame.setGeometry(0, 0, 360, 124)
        frame.setStyleSheet(
            """
            QFrame {
                background-color: #1f2937;
                border: 1px solid #374151;
                border-radius: 8px;
            }
            QLabel#title {
                color: #ffffff;
                font-weight: 700;
                font-size: 13px;
            }
            QLabel#message {
                color: #e5e7eb;
                font-size: 12px;
            }
            QPushButton {
                border-radius: 4px;
                padding: 4px 10px;
            }
            QPushButton#installBtn {
                background-color: #2563eb;
                color: white;
                border: 1px solid #2563eb;
                font-weight: 600;
            }
            QPushButton#installBtn:hover {
                background-color: #1d4ed8;
            }
            QPushButton#installBtn:pressed {
                background-color: #1e40af;
                border: 1px solid #1e3a8a;
                padding-top: 5px;
                padding-bottom: 3px;
            }
            QPushButton#installBtn:disabled {
                background-color: #3b4763;
                color: #cbd5f5;
                border: 1px solid #3b4763;
            }
            QPushButton#closeBtn {
                background-color: transparent;
                color: #d1d5db;
                border: 1px solid #4b5563;
            }
            QPushButton#closeBtn:hover {
                background-color: #374151;
            }
            """
        )

        root = QVBoxLayout(frame)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        title_row = QHBoxLayout()
        title = QLabel(f"업데이트 가능: v{latest_version}")
        title.setObjectName("title")
        dismiss = QPushButton("✕")
        dismiss.setObjectName("closeBtn")
        dismiss.setFixedSize(26, 24)
        dismiss.clicked.connect(self._slide_out)
        title_row.addWidget(title)
        title_row.addStretch(1)
        title_row.addWidget(dismiss)
        root.addLayout(title_row)

        message = QLabel(notes.strip() or "새 버전이 준비되었습니다. 지금 설치할 수 있습니다.")
        message.setObjectName("message")
        message.setWordWrap(True)
        root.addWidget(message)

        actions = QHBoxLayout()
        actions.addStretch(1)
        self._close_btn = QPushButton("닫기")
        self._close_btn.setObjectName("closeBtn")
        self._close_btn.clicked.connect(self._slide_out)
        self._install_btn = QPushButton("설치")
        self._install_btn.setObjectName("installBtn")
        self._install_btn.clicked.connect(self._on_install_clicked)
        actions.addWidget(self._close_btn)
        actions.addWidget(self._install_btn)
        root.addLayout(actions)

        # Braille spinner frames animated while the install action is in-flight.
        self._spinner_frames = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]
        self._spinner_idx = 0
        self._spinner_timer = QTimer(self)
        self._spinner_timer.setInterval(100)
        self._spinner_timer.timeout.connect(self._tick_spinner)

    def _tick_spinner(self):
        self._spinner_idx = (self._spinner_idx + 1) % len(self._spinner_frames)
        frame = self._spinner_frames[self._spinner_idx]
        self._install_btn.setText(f"설치 중 {frame}")

    def _on_install_clicked(self):
        # Give immediate visual feedback before the (potentially blocking)
        # download starts on the main thread.
        self._install_btn.setEnabled(False)
        self._close_btn.setEnabled(False)
        self._install_btn.setText(f"설치 중 {self._spinner_frames[0]}")
        self._spinner_timer.start()
        # Force an immediate repaint so the disabled/spinner state is visible
        # before we yield control to the (synchronous) install pipeline.
        self._install_btn.repaint()
        QApplication.processEvents()
        # Defer the emit and the slide-out to the next event-loop turn so the
        # disabled/spinner state has a chance to render before the download
        # starts blocking the UI thread.
        QTimer.singleShot(0, self.install_clicked.emit)
        QTimer.singleShot(150, self._slide_out)

    def show_toast(self):
        """Fallback self-positioned show. Prefer :meth:`show_at` via ToastManager."""
        screen_full = QApplication.primaryScreen().geometry()
        screen_avail = QApplication.primaryScreen().availableGeometry()
        x = screen_avail.right() - self.width() - 10
        target_y = screen_avail.bottom() - self.height() - 10
        start_y = screen_full.bottom()
        self.show_at(QPoint(x, target_y), QPoint(x, start_y))

    def show_at(self, target_pos: QPoint, start_pos: QPoint):
        self.move(start_pos)
        self.show()
        self._anim.setStartValue(start_pos)
        self._anim.setEndValue(target_pos)
        self._anim.start()

    def _slide_out(self):
        if self._closing:
            return
        self._closing = True
        end_pos = QPoint(self.pos().x(), self.pos().y() + 120)
        self._anim.stop()
        self._anim.setStartValue(self.pos())
        self._anim.setEndValue(end_pos)
        self._anim.finished.connect(self._on_close)
        self._anim.start()

    def _on_close(self):
        if self._spinner_timer.isActive():
            self._spinner_timer.stop()
        self.closed.emit(self)
        self.close()
