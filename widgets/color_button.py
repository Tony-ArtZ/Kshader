"""Compact QColorDialog swatch button with live color preview."""

from ..qt_compat import (
    PointingHandCursor,
    QtCore,
    QtGui,
    QtWidgets,
    exec_dialog,
)


class ColorButton(QtWidgets.QPushButton):
    colorChanged = QtCore.pyqtSignal(QtGui.QColor)
    colorCommitted = QtCore.pyqtSignal(QtGui.QColor)

    def __init__(self, initial_color="#FFFFFF", label="", parent=None):
        super().__init__(parent)
        self._color = QtGui.QColor(initial_color)
        self._prefix = label
        self.setCursor(PointingHandCursor)
        self.setMinimumHeight(24)
        self.clicked.connect(self._open_dialog)
        self._refresh_style()

    def color(self) -> QtGui.QColor:
        return QtGui.QColor(self._color)

    def rgb_tuple(self):
        return (
            self._color.redF(),
            self._color.greenF(),
            self._color.blueF(),
        )

    def setColor(self, color: QtGui.QColor, emit_signal=True):
        if color.isValid() and color != self._color:
            self._color = QtGui.QColor(color)
            self._refresh_style()
            if emit_signal:
                self.colorChanged.emit(self.color())

    def _refresh_style(self):
        lum = (
            0.299 * self._color.redF()
            + 0.587 * self._color.greenF()
            + 0.114 * self._color.blueF()
        )
        fg = "#111111" if lum > 0.55 else "#F4F4F4"
        hex_str = self._color.name().upper()
        self.setText(self._prefix or hex_str)
        self.setToolTip(hex_str)
        self.setStyleSheet(
            f"""
            QPushButton {{
                background-color: {hex_str};
                color: {fg};
                border: 1px solid #555555;
                border-radius: 4px;
                padding: 2px 8px;
                font-weight: 600;
                font-size: 11px;
            }}
            QPushButton:hover {{
                border: 1px solid #999999;
            }}
            """
        )

    def _open_dialog(self):
        dlg = QtWidgets.QColorDialog(self._color, self)
        dlg.setWindowTitle("Select Color")
        # While dragging inside dialog: update button swatch and emit colorChanged (debounced in docker)
        dlg.currentColorChanged.connect(lambda c: self.setColor(c, emit_signal=True))
        old_color = QtGui.QColor(self._color)
        if exec_dialog(dlg):
            final_color = dlg.currentColor()
            self.setColor(final_color, emit_signal=True)
            self.colorCommitted.emit(self.color())
        else:
            self.setColor(old_color, emit_signal=True)
            self.colorCommitted.emit(self.color())
