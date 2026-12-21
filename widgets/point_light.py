"""A movable point light on a miniature of the selected flats."""

from ..qt_compat import (Antialiasing, Format_ARGB32, LeftButton, PointingHandCursor,
                         QtCore, QtGui, QtWidgets, SmoothPixmapTransform)


class PointLight(QtWidgets.QWidget):
    moved = QtCore.pyqtSignal(float, float)
    committed = QtCore.pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setFixedSize(128, 128)
        self.setCursor(PointingHandCursor)
        self.setToolTip("Drag the dot to position the light on your artwork.")
        self.image = None
        self.color = QtGui.QColor("#FFEEDD")
        self.x_pos = self.y_pos = .5
        self.reach = .48

    def set_surface(self, surface):
        self.image = None
        if surface:
            w, h = surface.w, surface.h
            image = QtGui.QImage(surface.flat, w, h, w*4, Format_ARGB32)
            scale = 256 / max(w, h)
            self.image = image.scaled(max(1, round(w*scale)), max(1, round(h*scale))).copy()
        self.update()

    def _frame(self):
        w, h = (self.image.width(), self.image.height()) if self.image else (1,1)
        scale = 118/max(w,h)
        return QtCore.QRectF(64-w*scale/2, 64-h*scale/2, w*scale, h*scale)

    def _move(self, event):
        pos = event.position() if hasattr(event, "position") else event.pos()
        frame = self._frame()
        self.x_pos = max(0, min(1, (pos.x()-frame.left())/frame.width()))
        self.y_pos = max(0, min(1, (pos.y()-frame.top())/frame.height()))
        self.update()
        self.moved.emit(self.x_pos, self.y_pos)

    def mousePressEvent(self, event):
        if event.button() == LeftButton:
            self._move(event)

    def mouseMoveEvent(self, event):
        if event.buttons() & LeftButton:
            self._move(event)

    def mouseReleaseEvent(self, event):
        if event.button() == LeftButton:
            self._move(event)
            self.committed.emit()

    def paintEvent(self, event):
        frame = self._frame()
        p = QtGui.QPainter(self)
        p.setRenderHint(Antialiasing)
        p.setRenderHint(SmoothPixmapTransform)
        p.fillRect(frame, QtGui.QColor("#283244"))
        if self.image:
            p.drawImage(frame, self.image)
        center = QtCore.QPointF(frame.left()+frame.width()*self.x_pos,
                               frame.top()+frame.height()*self.y_pos)
        p.setClipRect(frame)
        glow = QtGui.QRadialGradient(center, self.reach*118)
        color = QtGui.QColor(self.color)
        color.setAlpha(210)
        glow.setColorAt(0, color)
        color.setAlpha(0)
        glow.setColorAt(1, color)
        p.fillRect(frame, QtGui.QBrush(glow))
        p.setClipping(False)
        p.setPen(QtGui.QPen(QtGui.QColor("#192132"), 2))
        p.setBrush(self.color)
        p.drawEllipse(center, 5., 5.)
        p.end()
