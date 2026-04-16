from __future__ import annotations

from PyQt6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QProgressBar


class StepProgressWidget(QWidget):
    DEFAULT_STEPS = ["fetch", "download", "stamp", "save", "print"]
    LABELS = {
        "fetch": "메일검색",
        "download": "PDF저장",
        "stamp": "도장합성",
        "save": "저장",
        "print": "출력",
    }

    def __init__(self, parent=None):
        super().__init__(parent)
        self._step_labels: dict[str, QLabel] = {}
        self._completed: set[str] = set()
        self.STEPS = self.DEFAULT_STEPS.copy()

        layout = QVBoxLayout(self)
        row = QHBoxLayout()
        self._row = row
        self._layout = layout
        self._render_steps()
        layout.addLayout(row)

        self.progress = QProgressBar()
        self.progress.setRange(0, len(self.STEPS))
        self.progress.setValue(0)
        layout.addWidget(self.progress)

    def _render_steps(self) -> None:
        while self._row.count():
            item = self._row.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._step_labels.clear()
        for step in self.STEPS:
            label = QLabel(f"○ {self.LABELS.get(step, step)}")
            self._step_labels[step] = label
            self._row.addWidget(label)

    def reset(self) -> None:
        self._completed.clear()
        for step in self.STEPS:
            self._step_labels[step].setText(f"○ {self.LABELS.get(step, step)}")
        self.progress.setValue(0)
        self.progress.setRange(0, len(self.STEPS))

    def set_steps(self, steps: list[str]) -> None:
        normalized = [step for step in steps if step in self.LABELS]
        if not normalized:
            normalized = self.DEFAULT_STEPS.copy()
        self.STEPS = normalized
        self._completed.clear()
        self._render_steps()
        self.progress.setRange(0, len(self.STEPS))
        self.progress.setValue(0)

    def mark_step(self, step: str, success: bool = True) -> None:
        if step not in self._step_labels:
            return
        icon = "●" if success else "✕"
        self._step_labels[step].setText(f"{icon} {self.LABELS[step]}")
        if success and step not in self._completed:
            self._completed.add(step)
            self.progress.setValue(len(self._completed))
