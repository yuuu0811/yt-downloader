"""A small sliding switch: sun on the left for light, moon on the right for dark."""

from __future__ import annotations

import math

from PySide6.QtCore import Property, QEasingCurve, QPointF, QPropertyAnimation, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QKeyEvent, QMouseEvent, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

_TRACK_LIGHT = QColor("#DCE3F3")
_TRACK_DARK = QColor("#3A4096")
_KNOB_LIGHT = QColor("#FFFFFF")
_KNOB_DARK = QColor("#12141C")
_SUN = QColor("#F0A020")
_MOON = QColor("#D3D7FF")
_FOCUS = QColor("#868EFF")


def _mix(a: QColor, b: QColor, t: float) -> QColor:
    return QColor(
        round(a.red() + (b.red() - a.red()) * t),
        round(a.green() + (b.green() - a.green()) * t),
        round(a.blue() + (b.blue() - a.blue()) * t),
    )


class ThemeToggle(QWidget):
    """Emits ``toggled(True)`` when switched to dark, ``toggled(False)`` for light."""

    toggled = Signal(bool)

    WIDTH, HEIGHT, MARGIN = 54, 28, 3

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._dark = False
        self._position = 0.0            # 0 = light (knob left), 1 = dark (knob right)
        self._animation = QPropertyAnimation(self, b"position", self)
        self._animation.setDuration(260)
        self._animation.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)

    def sizeHint(self) -> QSize:
        return QSize(self.WIDTH, self.HEIGHT)

    # -- state ---------------------------------------------------------------

    def isDark(self) -> bool:
        return self._dark

    def setDark(self, dark: bool, animate: bool = True) -> None:
        if dark == self._dark and self._animation.state() != QPropertyAnimation.State.Running:
            return
        self._dark = dark
        self._animation.stop()
        if animate and self.isVisible():
            self._animation.setStartValue(self._position)
            self._animation.setEndValue(1.0 if dark else 0.0)
            self._animation.start()
        else:
            self._set_position(1.0 if dark else 0.0)

    def _get_position(self) -> float:
        return self._position

    def _set_position(self, value: float) -> None:
        self._position = max(0.0, min(1.0, float(value)))
        self.update()

    position = Property(float, _get_position, _set_position)

    # -- input ---------------------------------------------------------------

    def _flip(self) -> None:
        self.setDark(not self._dark)
        self.toggled.emit(self._dark)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self._flip()
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._flip()
            return
        super().keyPressEvent(event)

    # -- painting ------------------------------------------------------------

    def paintEvent(self, _event) -> None:
        t = self._position
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        track = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        radius = track.height() / 2
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_mix(_TRACK_LIGHT, _TRACK_DARK, t))
        painter.drawRoundedRect(track, radius, radius)

        if self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(_FOCUS, 1.5))
            painter.drawRoundedRect(track.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
            painter.setPen(Qt.PenStyle.NoPen)

        diameter = self.height() - 2 * self.MARGIN
        travel = self.width() - 2 * self.MARGIN - diameter
        knob = QRectF(self.MARGIN + travel * t, self.MARGIN, diameter, diameter)
        painter.setBrush(_mix(_KNOB_LIGHT, _KNOB_DARK, t))
        painter.drawEllipse(knob)

        centre = knob.center()
        # The sun fades out over the first half of the slide and the moon fades in
        # over the second, so the two never overlap. Each turns as it goes, which
        # makes the change read as one motion.
        sun_opacity = max(0.0, 1.0 - 2.0 * t)
        moon_opacity = max(0.0, 2.0 * t - 1.0)
        if sun_opacity > 0.0:
            painter.save()
            painter.setOpacity(sun_opacity)
            painter.translate(centre)
            painter.rotate(120 * t)
            self._paint_sun(painter, diameter)
            painter.restore()
        if moon_opacity > 0.0:
            painter.save()
            painter.setOpacity(moon_opacity)
            painter.translate(centre)
            painter.rotate(-120 * (1.0 - t))
            self._paint_moon(painter, diameter)
            painter.restore()

    @staticmethod
    def _paint_sun(painter: QPainter, diameter: float) -> None:
        core = diameter * 0.19
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_SUN)
        painter.drawEllipse(QPointF(0, 0), core, core)
        painter.setPen(QPen(_SUN, max(1.3, diameter * 0.075), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        inner, outer = diameter * 0.29, diameter * 0.38
        for step in range(8):
            angle = math.radians(step * 45)
            direction = QPointF(math.cos(angle), math.sin(angle))
            painter.drawLine(direction * inner, direction * outer)

    @staticmethod
    def _paint_moon(painter: QPainter, diameter: float) -> None:
        radius = diameter * 0.30
        disc = QPainterPath()
        disc.addEllipse(QPointF(0, 0), radius, radius)
        bite = QPainterPath()
        bite.addEllipse(QPointF(radius * 0.55, -radius * 0.40), radius * 0.88, radius * 0.88)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_MOON)
        painter.drawPath(disc.subtracted(bite))
