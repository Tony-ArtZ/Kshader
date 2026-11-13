"""Interactive 3D Light Sphere widget supporting front hemisphere and outer rim-light zone."""

import math
from ..qt_compat import (
    AlignCenter,
    Antialiasing,
    Format_ARGB32,
    LeftButton,
    PointingHandCursor,
    QtCore,
    QtGui,
    QtWidgets,
    RightButton,
)


class LightSphereWidget(QtWidgets.QWidget):
    """160x160 circular gizmo mapping 2D drag coordinates (u, v) to 3D light vector L."""

    lightChanged = QtCore.pyqtSignal(float, float, bool)  # (u, v, is_dragging)
    lightCommitted = QtCore.pyqtSignal(float, float)

    MAX_RIM_RADIUS = 1.35

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(160, 160)
        self.setCursor(PointingHandCursor)
        self._u = -0.45
        self._v = -0.55
        self._main_light_color = QtGui.QColor("#FFF0DD")
        self._highlight_color = QtGui.QColor("#FFFFFF")
        self._shadow_color = QtGui.QColor("#2B234A")
        self._dragging = False
        self._sphere_cache = None
        self._cache_dirty = True

    def light_coords(self):
        return (self._u, self._v)

    @property
    def _light_color(self):
        return self._highlight_color

    @_light_color.setter
    def _light_color(self, val):
        self._highlight_color = QtGui.QColor(val)

    def light_vector(self):
        return self.uv_to_light_vector(self._u, self._v)

    @classmethod
    def uv_to_light_vector(cls, u: float, v: float):
        r2 = u * u + v * v
        r = math.sqrt(r2)
        if r <= 1.0:
            lz = math.sqrt(max(0.0, 1.0 - r2))
            return (u, -v, lz)
        r_clamped = min(r, cls.MAX_RIM_RADIUS)
        theta = ((r_clamped - 1.0) / 0.35) * (math.pi * 0.5)
        inv_r = 1.0 / max(r, 1e-6)
        cos_t = math.cos(theta)
        return (u * inv_r * cos_t, -v * inv_r * cos_t, -math.sin(theta))

    def setLightUV(self, u: float, v: float, emit_signal=True):
        r = math.hypot(u, v)
        if r > self.MAX_RIM_RADIUS:
            scale = self.MAX_RIM_RADIUS / r
            u *= scale
            v *= scale
        self._u = float(u)
        self._v = float(v)
        self._cache_dirty = True
        self.update()
        if emit_signal:
            self.lightChanged.emit(self._u, self._v, self._dragging)

    def resetLight(self):
        self.setLightUV(-0.45, -0.55, emit_signal=True)
        self.lightCommitted.emit(self._u, self._v)

    def setColors(
        self,
        main_light_color: QtGui.QColor,
        highlight_color: QtGui.QColor,
        shadow_color: QtGui.QColor = None,
    ):
        if shadow_color is None:
            # Backwards compatibility: setColors(light_color, shadow_color)
            self._main_light_color = QtGui.QColor(main_light_color)
            self._highlight_color = QtGui.QColor(main_light_color)
            self._shadow_color = QtGui.QColor(highlight_color)
        else:
            self._main_light_color = QtGui.QColor(main_light_color)
            self._highlight_color = QtGui.QColor(highlight_color)
            self._shadow_color = QtGui.QColor(shadow_color)
        self._cache_dirty = True
        self.update()

    def azimuth_elevation_text(self) -> str:
        lx, ly, lz = self.light_vector()
        az = math.degrees(math.atan2(lx, lz if abs(lz) > 1e-4 else 1e-4))
        el = math.degrees(math.asin(max(-1.0, min(1.0, ly))))
        zone = "RIM" if lz < 0.0 else "FRONT"
        return f"Az {az:+.0f}° | El {el:+.0f}° [{zone}]"

    def _widget_pos_to_uv(self, pos: QtCore.QPointF):
        cx = self.width() * 0.5
        cy = self.height() * 0.5
        inner_radius = min(cx, cy) / self.MAX_RIM_RADIUS - 3.0
        u = (pos.x() - cx) / inner_radius
        v = (pos.y() - cy) / inner_radius
        r = math.hypot(u, v)
        if r > self.MAX_RIM_RADIUS:
            u *= self.MAX_RIM_RADIUS / r
            v *= self.MAX_RIM_RADIUS / r
        return u, v

    def mousePressEvent(self, event):
        if event.button() == LeftButton:
            self._dragging = True
            p = (
                event.position()
                if hasattr(event, "position")
                else QtCore.QPointF(event.pos())
            )
            u, v = self._widget_pos_to_uv(p)
            self.setLightUV(u, v, emit_signal=True)
        elif event.button() == RightButton:
            self.resetLight()

    def mouseMoveEvent(self, event):
        if self._dragging:
            p = (
                event.position()
                if hasattr(event, "position")
                else QtCore.QPointF(event.pos())
            )
            u, v = self._widget_pos_to_uv(p)
            self.setLightUV(u, v, emit_signal=True)

    def mouseReleaseEvent(self, event):
        if event.button() == LeftButton and self._dragging:
            self._dragging = False
            self.lightChanged.emit(self._u, self._v, False)
            self.lightCommitted.emit(self._u, self._v)

    def _render_sphere_image(self, diameter: int) -> QtGui.QImage:
        img = QtGui.QImage(diameter, diameter, Format_ARGB32)
        img.fill(0)
        lx, ly, lz = self.light_vector()

        ml_r, ml_g, ml_b = (
            self._main_light_color.red(),
            self._main_light_color.green(),
            self._main_light_color.blue(),
        )
        hl_r, hl_g, hl_b = (
            self._highlight_color.red(),
            self._highlight_color.green(),
            self._highlight_color.blue(),
        )
        sr, sg, sb = (
            self._shadow_color.red(),
            self._shadow_color.green(),
            self._shadow_color.blue(),
        )

        # Half-vector with view (0, 0, 1) for subtle specular dot
        hx, hy, hz = lx, ly, lz + 1.0
        hlen = math.sqrt(hx * hx + hy * hy + hz * hz) or 1.0
        hx /= hlen
        hy /= hlen
        hz /= hlen

        inv_r = 2.0 / max(1, diameter - 1)
        for py in range(diameter):
            ny = 1.0 - py * inv_r  # +Y up
            for px in range(diameter):
                nx = px * inv_r - 1.0
                r2 = nx * nx + ny * ny
                if r2 > 1.0:
                    continue
                nz = math.sqrt(1.0 - r2)
                ndotl = nx * lx + ny * ly + nz * lz
                diff = max(0.0, min(1.0, (ndotl + 0.25) / 1.25))
                ndoth = max(0.0, nx * hx + ny * hy + nz * hz)
                spec = (ndoth**24) * 0.65

                # Fresnel rim highlight when backlit
                rim = ((1.0 - nz) ** 2.5) * max(0.0, -lz) * 0.90

                # Diffuse body blends from shadow to main light
                r_diff = sr + (ml_r - sr) * diff
                g_diff = sg + (ml_g - sg) * diff
                b_diff = sb + (ml_b - sb) * diff

                # Specular + rim highlight
                h_factor = min(1.0, spec + rim)
                r = int(min(255, r_diff * (1.0 - h_factor * 0.55) + hl_r * h_factor))
                g = int(min(255, g_diff * (1.0 - h_factor * 0.55) + hl_g * h_factor))
                b = int(min(255, b_diff * (1.0 - h_factor * 0.55) + hl_b * h_factor))

                # Anti-aliased outer edge
                dist_edge = 1.0 - math.sqrt(r2)
                alpha = int(max(0.0, min(1.0, dist_edge * diameter * 0.5)) * 255)
                img.setPixelColor(px, py, QtGui.QColor(r, g, b, alpha))
        return img

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(Antialiasing, True)

        cx = self.width() * 0.5
        cy = self.height() * 0.5
        inner_r = min(cx, cy) / self.MAX_RIM_RADIUS - 3.0
        outer_r = inner_r * self.MAX_RIM_RADIUS

        # Outer rim-light zone background
        painter.setPen(
            QtGui.QPen(
                QtGui.QColor(110, 115, 130, 140),
                1.0,
                QtCore.Qt.PenStyle.DashLine
                if hasattr(QtCore.Qt, "PenStyle")
                else QtCore.Qt.DashLine,
            )
        )
        painter.setBrush(QtGui.QColor(28, 30, 36, 180))
        painter.drawEllipse(QtCore.QPointF(cx, cy), outer_r, outer_r)

        # Cached shaded sphere bitmap
        diam = max(16, int(round(inner_r * 2.0)))
        if (
            self._cache_dirty
            or self._sphere_cache is None
            or self._sphere_cache.width() != diam
        ):
            self._sphere_cache = self._render_sphere_image(diam)
            self._cache_dirty = False

        painter.drawImage(
            QtCore.QRectF(cx - inner_r, cy - inner_r, inner_r * 2.0, inner_r * 2.0),
            self._sphere_cache,
        )

        # Inner sphere equator ring
        r_now = math.hypot(self._u, self._v)
        ring_color = (
            QtGui.QColor(255, 210, 102, 220)
            if r_now > 1.0
            else QtGui.QColor(180, 185, 200, 150)
        )
        painter.setPen(QtGui.QPen(ring_color, 1.4))
        painter.setBrush(
            QtCore.Qt.BrushStyle.NoBrush
            if hasattr(QtCore.Qt, "BrushStyle")
            else QtCore.Qt.NoBrush
        )
        painter.drawEllipse(QtCore.QPointF(cx, cy), inner_r, inner_r)

        # Subtle crosshair
        painter.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255, 45), 1.0))
        painter.drawLine(
            QtCore.QPointF(cx - inner_r * 0.85, cy),
            QtCore.QPointF(cx + inner_r * 0.85, cy),
        )
        painter.drawLine(
            QtCore.QPointF(cx, cy - inner_r * 0.85),
            QtCore.QPointF(cx, cy + inner_r * 0.85),
        )

        # Light handle indicator
        hx = cx + self._u * inner_r
        hy = cy + self._v * inner_r
        painter.setPen(QtGui.QPen(QtGui.QColor(20, 20, 25, 230), 2.0))
        painter.setBrush(self._highlight_color)
        painter.drawEllipse(QtCore.QPointF(hx, hy), 6.0, 6.0)
        painter.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255, 240), 1.2))
        painter.drawEllipse(QtCore.QPointF(hx, hy), 6.0, 6.0)
