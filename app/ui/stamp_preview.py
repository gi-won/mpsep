from __future__ import annotations

from collections import OrderedDict
from dataclasses import replace
import os

from PyQt6.QtCore import QRect, Qt, pyqtSignal
from PyQt6.QtGui import QPainter, QPixmap
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
    QDialogButtonBox,
)

import fitz

from app.core.stamp_engine import get_pdf_page_count, get_pdf_page_size, render_page_only
from app.models.profile import StampConfig


class StampPreviewCanvas(QWidget):
    position_changed = pyqtSignal(float, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(420, 560)
        self._bg = QPixmap()
        self._overlay = QPixmap()
        self._x_pct = 50.0
        self._y_pct = 50.0
        self._scale_pct = 100
        self._dragging = False
        self._page_w_pt = 595.0
        self._page_h_pt = 842.0
        self._img_w_pt = 100.0
        self._img_h_pt = 100.0

    def set_background(self, pixmap: QPixmap) -> None:
        self._bg = pixmap
        self.update()

    def set_overlay(self, pixmap: QPixmap) -> None:
        self._overlay = pixmap
        self.update()

    def set_page_size_points(self, width_pt: float, height_pt: float) -> None:
        if width_pt > 0 and height_pt > 0:
            self._page_w_pt = width_pt
            self._page_h_pt = height_pt
            self.update()

    def set_overlay_size_points(self, width_pt: float, height_pt: float) -> None:
        if width_pt > 0 and height_pt > 0:
            self._img_w_pt = width_pt
            self._img_h_pt = height_pt
            self.update()

    def set_state(self, x_pct: float, y_pct: float, scale_pct: int) -> None:
        self._x_pct = max(0.0, min(100.0, x_pct))
        self._y_pct = max(0.0, min(100.0, y_pct))
        self._scale_pct = max(10, min(200, scale_pct))
        self.update()

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.fillRect(self.rect(), Qt.GlobalColor.darkGray)

        bg_rect = self._background_rect()
        if not self._bg.isNull():
            painter.drawPixmap(bg_rect, self._bg)
        else:
            painter.setPen(Qt.GlobalColor.white)
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "샘플 PDF를 선택하세요")

        overlay_rect = self._overlay_rect(bg_rect)
        if overlay_rect and not self._overlay.isNull():
            painter.drawPixmap(overlay_rect, self._overlay)
        elif self._overlay.isNull():
            painter.setPen(Qt.GlobalColor.yellow)
            painter.drawText(
                bg_rect, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignHCenter,
                "도장/도장방 이미지를 먼저 지정하세요",
            )

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() != Qt.MouseButton.LeftButton:
            return
        bg_rect = self._background_rect()
        ov = self._overlay_rect(bg_rect)
        if ov and ov.contains(event.position().toPoint()):
            self._dragging = True

    def mouseMoveEvent(self, event) -> None:  # type: ignore[override]
        if not self._dragging:
            return
        bg_rect = self._background_rect()
        if bg_rect.width() <= 0 or bg_rect.height() <= 0:
            return

        pos = event.position()
        x_pct = ((pos.x() - bg_rect.x()) / bg_rect.width()) * 100.0
        y_pct = ((pos.y() - bg_rect.y()) / bg_rect.height()) * 100.0
        self._x_pct = max(0.0, min(100.0, x_pct))
        self._y_pct = max(0.0, min(100.0, y_pct))
        self.position_changed.emit(self._x_pct, self._y_pct)
        self.update()

    def mouseReleaseEvent(self, _event) -> None:  # type: ignore[override]
        self._dragging = False

    def _background_rect(self):
        if self._bg.isNull():
            return self.rect().adjusted(20, 20, -20, -20)

        src_w, src_h = self._bg.width(), self._bg.height()
        dst_w, dst_h = self.width() - 20, self.height() - 20
        if src_w <= 0 or src_h <= 0 or dst_w <= 0 or dst_h <= 0:
            return self.rect()

        scale = min(dst_w / src_w, dst_h / src_h)
        w = int(src_w * scale)
        h = int(src_h * scale)
        x = (self.width() - w) // 2
        y = (self.height() - h) // 2
        return QRect(x, y, w, h)

    def _overlay_rect(self, bg_rect):
        if self._overlay.isNull() or bg_rect.width() <= 0 or bg_rect.height() <= 0:
            return None

        page_w = max(1.0, self._page_w_pt)
        page_h = max(1.0, self._page_h_pt)
        img_w = max(1.0, self._img_w_pt)
        img_h = max(1.0, self._img_h_pt)

        # stamp_engine과 동일한 포인트 기반 크기 계산
        scale = self._scale_pct / 100.0
        stamp_w = img_w * scale
        stamp_h = img_h * scale

        max_ratio = 0.8
        if stamp_w > page_w * max_ratio:
            ratio = (page_w * max_ratio) / stamp_w
            stamp_w *= ratio
            stamp_h *= ratio
        if stamp_h > page_h * max_ratio:
            ratio = (page_h * max_ratio) / stamp_h
            stamp_w *= ratio
            stamp_h *= ratio

        center_x = page_w * (self._x_pct / 100.0)
        center_y = page_h * (self._y_pct / 100.0)
        x0 = center_x - stamp_w / 2
        y0 = center_y - stamp_h / 2
        x1 = center_x + stamp_w / 2
        y1 = center_y + stamp_h / 2

        if x0 < 0:
            x1 -= x0
            x0 = 0
        if y0 < 0:
            y1 -= y0
            y0 = 0
        if x1 > page_w:
            x0 -= (x1 - page_w)
            x1 = page_w
        if y1 > page_h:
            y0 -= (y1 - page_h)
            y1 = page_h

        scale_x = bg_rect.width() / page_w
        scale_y = bg_rect.height() / page_h
        px_x = int(bg_rect.x() + x0 * scale_x)
        px_y = int(bg_rect.y() + y0 * scale_y)
        px_w = max(1, int((x1 - x0) * scale_x))
        px_h = max(1, int((y1 - y0) * scale_y))
        return QRect(px_x, px_y, px_w, px_h)


class StampPreviewDialog(QDialog):
    """도장/도장방 위치 미리보기 및 드래그 편집."""

    last_sample_pdf: str = ""
    _preview_cache: "OrderedDict[tuple[str, int, int], bytes]" = OrderedDict()
    _page_size_cache: "OrderedDict[tuple[str, int], tuple[float, float]]" = OrderedDict()
    _overlay_size_cache: "OrderedDict[str, tuple[float, float]]" = OrderedDict()
    _CACHE_LIMIT = 10

    def __init__(self, stamp_config: StampConfig, parent=None):
        super().__init__(parent)
        self.result_config = replace(stamp_config)
        saved_pdf = StampPreviewDialog.last_sample_pdf
        if saved_pdf and not os.path.exists(saved_pdf):
            StampPreviewDialog.last_sample_pdf = ""
            saved_pdf = ""

        self.setWindowTitle("도장/도장방 위치 미리보기")
        self.resize(980, 680)

        root = QHBoxLayout(self)
        self.canvas = StampPreviewCanvas(self)
        root.addWidget(self.canvas, 2)

        side = QVBoxLayout()
        root.addLayout(side, 1)

        form = QFormLayout()

        self.sample_pdf_edit = QLabel(os.path.basename(saved_pdf) if saved_pdf else "선택 안됨")
        self.pdf_btn = QPushButton("샘플 PDF 선택")
        self.pdf_btn.clicked.connect(self._choose_pdf)

        self.preset_combo = QComboBox()
        for key in self.result_config.PRESET_POSITIONS.keys():
            self.preset_combo.addItem(key, key)
        self.preset_combo.setCurrentText(self.result_config.position_preset)
        self.apply_preset_btn = QPushButton("프리셋 적용")
        self.apply_preset_btn.clicked.connect(self._apply_preset)

        self.scale_slider = QSlider(Qt.Orientation.Horizontal)
        self.scale_slider.setRange(10, 200)
        self.scale_slider.setValue(self.result_config.scale_percent)
        self.scale_slider.setTickPosition(QSlider.TickPosition.TicksBelow)
        self.scale_slider.setTickInterval(25)
        self.scale_label = QLabel(f"{self.result_config.scale_percent}%")
        self.scale_label.setFixedWidth(40)
        self.scale_slider.valueChanged.connect(self._on_scale_changed)
        scale_row = QHBoxLayout()
        scale_row.addWidget(self.scale_slider)
        scale_row.addWidget(self.scale_label)

        self.x_spin = QDoubleSpinBox()
        self.x_spin.setRange(0.0, 100.0)
        self.x_spin.setDecimals(1)
        self.x_spin.setValue(self.result_config.position_x_percent)
        self.x_spin.valueChanged.connect(self._on_xy_spin_changed)

        self.y_spin = QDoubleSpinBox()
        self.y_spin.setRange(0.0, 100.0)
        self.y_spin.setDecimals(1)
        self.y_spin.setValue(self.result_config.position_y_percent)
        self.y_spin.valueChanged.connect(self._on_xy_spin_changed)

        form.addRow("샘플 PDF", self.sample_pdf_edit)
        form.addRow("", self.pdf_btn)
        form.addRow("프리셋", self.preset_combo)
        form.addRow("", self.apply_preset_btn)
        form.addRow("크기(10~200%)", scale_row)
        form.addRow("X(%)", self.x_spin)
        form.addRow("Y(%)", self.y_spin)

        side.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        side.addStretch(1)
        side.addWidget(buttons)

        self.canvas.position_changed.connect(self._on_canvas_dragged)

        self._load_overlay()
        if saved_pdf:
            self._load_pdf(saved_pdf)
        self.canvas.set_state(
            self.result_config.position_x_percent,
            self.result_config.position_y_percent,
            self.result_config.scale_percent,
        )

    def _choose_pdf(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "샘플 PDF 선택",
            StampPreviewDialog.last_sample_pdf or "",
            "PDF Files (*.pdf)",
        )
        if path:
            self._load_pdf(path)

    def _load_pdf(self, pdf_path: str) -> None:
        try:
            page_count = get_pdf_page_count(pdf_path)
            page_index = 0
            if self.result_config.apply_to == "last_page":
                page_index = max(0, page_count - 1)

            preview_key = (pdf_path, page_index, 120)
            data = self._preview_cache.get(preview_key)
            if data is None:
                data = render_page_only(pdf_path, page_index=page_index, dpi=120)
                self._cache_put(self._preview_cache, preview_key, data)
            else:
                self._preview_cache.move_to_end(preview_key)

            pix = QPixmap()
            pix.loadFromData(data, "PNG")
            self.canvas.set_background(pix)

            size_key = (pdf_path, page_index)
            page_size = self._page_size_cache.get(size_key)
            if page_size is None:
                page_size = get_pdf_page_size(pdf_path, page_index=page_index)
                self._cache_put(self._page_size_cache, size_key, page_size)
            else:
                self._page_size_cache.move_to_end(size_key)

            page_w, page_h = page_size
            self.canvas.set_page_size_points(page_w, page_h)
            StampPreviewDialog.last_sample_pdf = pdf_path
            self.sample_pdf_edit.setText(os.path.basename(pdf_path))
        except Exception as exc:
            QMessageBox.warning(self, "MPSEP", f"PDF 미리보기 로드 실패: {exc}")

    def _load_overlay(self) -> None:
        path = self.result_config.image_path
        if not path or not os.path.exists(path):
            self.canvas.set_overlay(QPixmap())
            return
        pix = QPixmap(path)
        self.canvas.set_overlay(pix)

        cached_size = self._overlay_size_cache.get(path)
        if cached_size is not None:
            self._overlay_size_cache.move_to_end(path)
            self.canvas.set_overlay_size_points(cached_size[0], cached_size[1])
            return

        try:
            img_doc = fitz.open(path)
            img_rect = img_doc[0].rect
            self.canvas.set_overlay_size_points(img_rect.width, img_rect.height)
            self._cache_put(
                self._overlay_size_cache,
                path,
                (img_rect.width, img_rect.height),
            )
            img_doc.close()
        except Exception:
            pass

    def _apply_preset(self) -> None:
        key = self.preset_combo.currentData()
        if key in self.result_config.PRESET_POSITIONS:
            x, y = self.result_config.PRESET_POSITIONS[key]
            self.result_config.position_mode = "preset"
            self.result_config.position_preset = key
            self.result_config.position_x_percent = x
            self.result_config.position_y_percent = y
            self.x_spin.setValue(x)
            self.y_spin.setValue(y)
            self.canvas.set_state(x, y, self.scale_slider.value())

    def _on_scale_changed(self, value: int) -> None:
        self.scale_label.setText(f"{value}%")
        self.result_config.scale_percent = value
        self.canvas.set_state(self.x_spin.value(), self.y_spin.value(), value)

    def _on_xy_spin_changed(self) -> None:
        self.result_config.position_mode = "custom"
        self.result_config.position_x_percent = self.x_spin.value()
        self.result_config.position_y_percent = self.y_spin.value()
        self.canvas.set_state(self.x_spin.value(), self.y_spin.value(), self.scale_slider.value())

    def _on_canvas_dragged(self, x_pct: float, y_pct: float) -> None:
        self.result_config.position_mode = "custom"
        self.result_config.position_x_percent = x_pct
        self.result_config.position_y_percent = y_pct
        self.x_spin.blockSignals(True)
        self.y_spin.blockSignals(True)
        self.x_spin.setValue(x_pct)
        self.y_spin.setValue(y_pct)
        self.x_spin.blockSignals(False)
        self.y_spin.blockSignals(False)

    def accept(self) -> None:  # type: ignore[override]
        self.result_config.scale_percent = self.scale_slider.value()
        self.result_config.position_x_percent = self.x_spin.value()
        self.result_config.position_y_percent = self.y_spin.value()
        super().accept()

    @classmethod
    def _cache_put(cls, cache: OrderedDict, key, value) -> None:
        cache[key] = value
        cache.move_to_end(key)
        while len(cache) > cls._CACHE_LIMIT:
            cache.popitem(last=False)
