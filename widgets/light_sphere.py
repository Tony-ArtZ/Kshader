"""Directional light pad. The disc faces forward and the outer track controls rim light."""

import math
from ..engine.direction import DEFAULT_U, DEFAULT_V, MAX_RADIUS, clamp_pad, light_vector
from ..qt_compat import (
    Antialiasing, LeftButton, PointingHandCursor, QtCore, QtGui, QtWidgets, RightButton,
)


class LightSphereWidget(QtWidgets.QWidget):
    lightChanged = QtCore.pyqtSignal(float, float, bool)
    lightCommitted = QtCore.pyqtSignal(float, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(128, 128)
        self.setAccessibleName("Directional light")
        self.setCursor(PointingHandCursor)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)
        self._u, self._v = DEFAULT_U, DEFAULT_V
        self._dragging = False
        self.setColors(QtGui.QColor("#FFF2DC"), QtGui.QColor("#FFF9E6"), QtGui.QColor("#59587D"))

    def light_coords(self):
        return self._u, self._v

    def light_vector(self):
        return light_vector(self._u, self._v)

    def direction_name(self):
        if math.hypot(self._u, self._v) < .18:
            return "Front"
        zone = round(math.atan2(self._v, self._u) * 4 / math.pi) % 8
        name = ("Right", "Lower right", "Below", "Lower left",
                "Left", "Upper left", "Above", "Upper right")[zone]
        return "Rim · " + name.lower() if self.light_vector()[2] < 0 else name

    def setLightUV(self, u, v, emit_signal=True):
        self._u, self._v = clamp_pad(u, v)
        self.setAccessibleDescription(self.direction_name())
        self.update()
        if emit_signal:
            self.lightChanged.emit(self._u, self._v, self._dragging)

    def resetLight(self):
        self.setLightUV(DEFAULT_U, DEFAULT_V)
        self.lightCommitted.emit(self._u, self._v)

    def setColors(self, main_light_color, highlight_color, shadow_color):
        self._key = QtGui.QColor(main_light_color)
        self._glint = QtGui.QColor(highlight_color)
        self._shade = QtGui.QColor(shadow_color)
        self.update()

    def _radius(self):
        return (min(self.width(), self.height()) / 2 - 7) / MAX_RADIUS

    def _move(self, event):
        pos = event.position() if hasattr(event, "position") else event.pos()
        self.setLightUV((pos.x()-self.width()/2)/self._radius(),
                        (pos.y()-self.height()/2)/self._radius())

    def mousePressEvent(self, event):
        if event.button() == LeftButton:
            self._dragging = True
            self._move(event)
        elif event.button() == RightButton:
            self.resetLight()

    def mouseMoveEvent(self, event):
        if self._dragging:
            self._move(event)

    def mouseReleaseEvent(self, event):
        if event.button() == LeftButton and self._dragging:
            self._dragging = False
            self._move(event)
            self.lightCommitted.emit(self._u, self._v)

    def keyPressEvent(self, event):
        key = QtCore.Qt.Key
        steps = {key.Key_Left: (-1,0), key.Key_Right: (1,0),
                 key.Key_Up: (0,-1), key.Key_Down: (0,1)}
        if event.key() == key.Key_Home:
            self.resetLight()
        elif event.key() in steps:
            dx, dy = steps[event.key()]
            self.setLightUV(self._u + dx*.04, self._v + dy*.04)
            self.lightCommitted.emit(self._u, self._v)
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event):
        # Rotate the lit hemisphere onto the chosen direction. Its terminator
        # projects to an ellipse with a signed minor radius of light.z.
        p = QtGui.QPainter(self)
        p.setRenderHint(Antialiasing)
        p.translate(self.width()/2, self.height()/2)
        r = self._radius()
        zero = QtCore.QPointF()
        x, y, z = self.light_vector()
        p.setPen(QtGui.QPen(self.palette().highlight().color() if self.hasFocus()
                            else QtGui.QColor("#444C5B"), 1.5))
        p.setBrush(QtGui.QColor("#232A37"))
        p.drawEllipse(zero, r+17, r+17)
        p.save()
        for tick in range(24):
            major = tick % 3 == 0
            p.setPen(QtGui.QPen(QtGui.QColor("#CAD1DC" if major else "#808899"), 1.3))
            p.drawLine(QtCore.QPointF(r+6,0), QtCore.QPointF(r+(12 if major else 9),0))
            p.rotate(15)
        p.restore()
        p.rotate(math.degrees(math.atan2(-y,x)))
        shade = QtGui.QRadialGradient(QtCore.QPointF(-.35*r, -.12*r), 1.45*r)
        shade.setColorAt(0, self._shade.lighter(125))
        shade.setColorAt(1, self._shade.darker(155))
        p.setPen(QtGui.QPen(QtGui.QColor("#151B25"), 1))
        p.setBrush(shade)
        p.drawEllipse(zero, r, r)
        lit = QtGui.QPainterPath()
        lit.moveTo(0,-r)
        lit.arcTo(QtCore.QRectF(-r,-r,2*r,2*r),90,-180)
        for i in range(1, 41):
            t = i*math.pi/40
            lit.lineTo(-z*r*math.sin(t), r*math.cos(t))
        lit.closeSubpath()
        glow = QtGui.QRadialGradient(QtCore.QPointF(math.hypot(x,y)*r*.82,0), 1.56*r)
        glow.setColorAt(0, self._glint)
        glow.setColorAt(.42, self._key)
        glow.setColorAt(1, self._key.darker(168))
        p.fillPath(lit, glow)
        handle = QtCore.QPointF(math.hypot(self._u,self._v)*r, 0)
        p.setPen(QtGui.QPen(QtGui.QColor("#242B37"), 2))
        p.setBrush(self._glint)
        p.drawEllipse(handle, 6, 6)
        p.setPen(QtGui.QPen(QtGui.QColor("#FFFFFF"), 1))
        p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
        p.drawEllipse(handle, 7, 7)
        p.end()
