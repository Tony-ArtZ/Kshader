"""Unified PyQt5 (Krita 5.3) and PyQt6 (Krita 6.0) imports and enum abstractions."""

try:
    from PyQt6 import QtCore, QtGui, QtWidgets
    PYQT_VERSION = 6
except ImportError:
    from PyQt5 import QtCore, QtGui, QtWidgets
    PYQT_VERSION = 5


# Unified Enum Constants
if PYQT_VERSION == 6:
    AlignLeft = QtCore.Qt.AlignmentFlag.AlignLeft
    AlignRight = QtCore.Qt.AlignmentFlag.AlignRight
    AlignCenter = QtCore.Qt.AlignmentFlag.AlignCenter
    AlignVCenter = QtCore.Qt.AlignmentFlag.AlignVCenter

    Horizontal = QtCore.Qt.Orientation.Horizontal
    Vertical = QtCore.Qt.Orientation.Vertical

    LeftButton = QtCore.Qt.MouseButton.LeftButton
    RightButton = QtCore.Qt.MouseButton.RightButton

    PointingHandCursor = QtCore.Qt.CursorShape.PointingHandCursor

    Antialiasing = QtGui.QPainter.RenderHint.Antialiasing
    SmoothPixmapTransform = QtGui.QPainter.RenderHint.SmoothPixmapTransform

    Format_RGBA8888 = QtGui.QImage.Format.Format_RGBA8888
    Format_ARGB32 = QtGui.QImage.Format.Format_ARGB32

    PolicyExpanding = QtWidgets.QSizePolicy.Policy.Expanding
    PolicyPreferred = QtWidgets.QSizePolicy.Policy.Preferred
    PolicyMinimum = QtWidgets.QSizePolicy.Policy.Minimum
    PolicyFixed = QtWidgets.QSizePolicy.Policy.Fixed

    FrameHLine = QtWidgets.QFrame.Shape.HLine
    FrameSunken = QtWidgets.QFrame.Shadow.Sunken
    FrameNoFrame = QtWidgets.QFrame.Shape.NoFrame
else:
    AlignLeft = QtCore.Qt.AlignLeft
    AlignRight = QtCore.Qt.AlignRight
    AlignCenter = QtCore.Qt.AlignCenter
    AlignVCenter = QtCore.Qt.AlignVCenter

    Horizontal = QtCore.Qt.Horizontal
    Vertical = QtCore.Qt.Vertical

    LeftButton = QtCore.Qt.LeftButton
    RightButton = QtCore.Qt.RightButton

    PointingHandCursor = QtCore.Qt.PointingHandCursor

    Antialiasing = QtGui.QPainter.Antialiasing
    SmoothPixmapTransform = QtGui.QPainter.SmoothPixmapTransform

    Format_RGBA8888 = QtGui.QImage.Format_RGBA8888
    Format_ARGB32 = QtGui.QImage.Format_ARGB32

    PolicyExpanding = QtWidgets.QSizePolicy.Expanding
    PolicyPreferred = QtWidgets.QSizePolicy.Preferred
    PolicyMinimum = QtWidgets.QSizePolicy.Minimum
    PolicyFixed = QtWidgets.QSizePolicy.Fixed

    FrameHLine = QtWidgets.QFrame.HLine
    FrameSunken = QtWidgets.QFrame.Sunken
    FrameNoFrame = QtWidgets.QFrame.NoFrame


def exec_dialog(dialog):
    """Cross-version modal dialog execution."""
    return dialog.exec() if PYQT_VERSION == 6 else dialog.exec_()


__all__ = [
    "PYQT_VERSION",
    "QtCore",
    "QtGui",
    "QtWidgets",
    "AlignLeft",
    "AlignRight",
    "AlignCenter",
    "AlignVCenter",
    "Horizontal",
    "Vertical",
    "LeftButton",
    "RightButton",
    "PointingHandCursor",
    "Antialiasing",
    "SmoothPixmapTransform",
    "Format_RGBA8888",
    "Format_ARGB32",
    "PolicyExpanding",
    "PolicyPreferred",
    "PolicyMinimum",
    "PolicyFixed",
    "FrameHLine",
    "FrameSunken",
    "FrameNoFrame",
    "exec_dialog",
]
