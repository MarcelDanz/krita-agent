# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 the authors of the krita-agent repository
"""Send a stroke to Krita's canvas as simulated pen events.

The event sequence follows the stroke input of VVittgenstein's krita-mcp patch for Krita.
"""

import time

from PyQt5.QtCore import QEvent, QPointF, QRectF, Qt
from PyQt5.QtGui import QEnterEvent, QTabletEvent
from PyQt5.QtWidgets import QApplication, QMdiArea, QWidget

from .errors import require

CANVAS_CLASSES = ("KisOpenGLCanvas2", "KisQPainterCanvas")
PEN_ID = 901
INTERVAL_MS = 8


def find_canvas(window):
    """Return the widget that receives pen input in the active view, or None."""
    main = window.qwindow()
    area = main.findChild(QMdiArea)
    active = area.activeSubWindow() if area else None
    for widget in (active or main).findChildren(QWidget):
        if widget.metaObject().className() in CANVAS_CLASSES and widget.isVisible():
            return widget
    return None


def image_to_canvas(view):
    """Return the transform from image pixels to canvas widget coordinates."""
    to_flake, invertible = view.flakeToImageTransform().inverted()
    require(invertible, "Krita has not laid out the canvas yet. Try again.", -32004)
    return to_flake * view.flakeToCanvasTransform()


def fits_on_screen(canvas, view, samples):
    transform = image_to_canvas(view)
    area = QRectF(canvas.rect())
    return all(area.contains(transform.map(QPointF(s[0], s[1]))) for s in samples)


def draw_stroke(canvas, view, samples):
    """Draw one stroke. Each sample is (x, y, pressure, x_tilt, y_tilt) in image pixels."""
    transform = image_to_canvas(view)
    clock = int(time.monotonic() * 1000)

    def send(kind, sample, pressure, button=Qt.NoButton, buttons=Qt.NoButton):
        nonlocal clock
        clock += INTERVAL_MS
        local = transform.map(QPointF(sample[0], sample[1]))
        event = QTabletEvent(kind, local, _to_global(canvas, local), QTabletEvent.Stylus, QTabletEvent.Pen,
                             pressure, round(sample[3]), round(sample[4]), 0.0, 0.0, 0, Qt.NoModifier, PEN_ID,
                             button, buttons)
        event.setTimestamp(clock)
        proximity = kind in (QEvent.TabletEnterProximity, QEvent.TabletLeaveProximity)
        QApplication.sendEvent(QApplication.instance() if proximity else canvas, event)

    first, last = samples[0], samples[-1]
    canvas.setFocus(Qt.OtherFocusReason)
    start = transform.map(QPointF(first[0], first[1]))
    start_global = _to_global(canvas, start)
    in_window = QPointF(canvas.window().mapFromGlobal(start_global.toPoint()))
    send(QEvent.TabletEnterProximity, first, 0.0)
    QApplication.sendEvent(canvas, QEnterEvent(start, in_window, start_global))
    send(QEvent.TabletMove, first, 0.0)
    send(QEvent.TabletPress, first, first[2], Qt.LeftButton, Qt.LeftButton)
    try:
        for sample in samples[1:]:
            send(QEvent.TabletMove, sample, sample[2], Qt.NoButton, Qt.LeftButton)
    finally:
        send(QEvent.TabletRelease, last, 0.0, Qt.LeftButton)
        send(QEvent.TabletLeaveProximity, last, 0.0)


def _to_global(widget, local):
    # QWidget.mapToGlobal takes whole pixels in Qt 5. Keep the fraction.
    return QPointF(widget.mapToGlobal(local.toPoint())) + (local - QPointF(local.toPoint()))
