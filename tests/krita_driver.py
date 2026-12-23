# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 the authors of the krita-agent repository
"""Runs inside kritarunner: the real plugin and Krita engine with a stand-in for the canvas window.

Krita on macOS cannot open a window without a screen, so view, pen and tool switching are replaced here.
"""

import os
import traceback

from krita import Krita
from krita_mcp_bridge import pen, server, studio
from PyQt5.QtCore import QEvent, QEventLoop, QRect, QTimer
from PyQt5.QtGui import QTransform
from PyQt5.QtWidgets import QWidget

QUIT = os.environ["KRITA_MCP_TEST_DIR"]


class FakeView:
    def __init__(self):
        self.doc = None
        self.layer = None
        self.state = {"size": 40.0, "opacity": 1.0, "flow": 1.0, "blend": "normal", "rotation": 0.0, "eraser": False}
        self.state["preset"] = Krita.instance().resources("preset")["b) Basic-5 Size"]
        self.state["fg"] = self.state["bg"] = studio.brushes.managed("#000000")

    def document(self):
        return self.doc

    def __getattr__(self, name):
        keys = {"rushSize": "size", "aintingOpacity": "opacity", "aintingFlow": "flow", "urrentBlendingMode": "blend",
                "rushRotation": "rotation", "raserMode": "eraser", "urrentBrushPreset": "preset",
                "oreGroundColor": "fg", "oregroundColor": "fg", "ackGroundColor": "bg", "ackgroundColor": "bg"}
        if name.startswith("set"):
            return lambda value, key=keys[name[4:]]: self.state.__setitem__(key, value)
        return lambda key=keys[name[1:]]: self.state[key]


class TestStudio(studio.Studio):
    def __init__(self):
        self.fake = FakeView()

    def window(self):
        return self

    def activeView(self):
        return self.fake

    def showView(self, view):
        pass

    def view(self):
        studio.require(self.fake.doc is not None, "No document is open. Create or open one first.", -32004)
        return self.fake

    def active_layer(self, doc):
        return self.fake.layer

    def activate(self, doc, layer):
        self.fake.layer = layer

    def wait_for_canvas(self, fit=False):
        yield 1
        return self

    def show(self, doc):
        self.shown = getattr(self, "shown", []) + [(doc, doc.topLevelNodes()[0])]
        self.fake.doc, self.fake.layer = self.shown[-1]
        yield 1

    def ready_brush_tool(self, view):
        pass

    def discard(self, doc):
        doc.waitForDone()
        doc.setModified(False)
        self.shown.pop()
        self.fake.doc, self.fake.layer = self.shown[-1] if self.shown else (None, None)


def fake_draw(canvas, view, samples):
    size, doc = view.brushSize(), view.document()
    red, green, blue = (int(studio.brushes.hex_of(view.foregroundColor())[i:i + 2], 16) for i in (1, 3, 5))
    for x, y, pressure, _, _ in samples:
        side = max(1, int(size * pressure))
        rect = QRect(int(x - side / 2), int(y - side / 2), side, side).intersected(QRect(0, 0, doc.width(), doc.height()))
        if not rect.isEmpty() and pressure > 0:
            view.layer.setPixelData(bytes((blue, green, red, 255)) * (rect.width() * rect.height()),
                                    rect.x(), rect.y(), rect.width(), rect.height())
    doc.refreshProjection()
    doc.setModified(True)  # As a real stroke does through its undo step.


class RecordingCanvas(QWidget):
    def __init__(self):
        super().__init__()
        self.resize(400, 300)
        self.seen = []

    def event(self, event):
        if event.type() in (QEvent.TabletPress, QEvent.TabletMove, QEvent.TabletRelease):
            self.seen.append((event.type(), event.posF().x(), event.posF().y(), event.pressure(), event.xTilt(),
                              event.yTilt(), int(event.buttons())))
            event.accept()
            return True
        return super().event(event)


class ScaledView:
    def flakeToImageTransform(self):
        return QTransform.fromScale(2, 2)

    def flakeToCanvasTransform(self):
        return QTransform.fromTranslate(10, 20)


def check_pen():
    canvas, view = RecordingCanvas(), ScaledView()
    samples = [(20.0, 40.0, 0.25, 0, 0), (41.0, 60.0, 1.0, 30, -20), (100.0, 90.0, 0.5, 10, 5)]
    pen.draw_stroke(canvas, view, samples)
    expected = [(QEvent.TabletMove, 20, 40, 0, 0, 0, 0), (QEvent.TabletPress, 20, 40, 0.25, 0, 0, 1),
                (QEvent.TabletMove, 30.5, 50, 1, 30, -20, 1), (QEvent.TabletMove, 60, 65, 0.5, 10, 5, 1),
                (QEvent.TabletRelease, 60, 65, 0, 10, 5, 0)]
    if canvas.seen != expected:
        raise AssertionError(f"Pen events differ: {canvas.seen}")
    if not pen.fits_on_screen(canvas, view, samples) or pen.fits_on_screen(canvas, view, [(900.0, 10.0, 1, 0, 0)]):
        raise AssertionError("fits_on_screen is wrong")


def main(*args):
    try:
        check_pen()
        pen.draw_stroke = fake_draw
        pen.fits_on_screen = lambda *a: True
        keep = TestStudio()
        rpc = server.RpcServer(keep)
        ok = rpc.start(int(os.environ["KRITA_MCP_PORT"]))
        with open(os.path.join(QUIT, "ready"), "w") as f:
            f.write("ok" if ok else rpc.status())
        loop, timer = QEventLoop(), QTimer()
        timer.timeout.connect(lambda: os.path.exists(os.path.join(QUIT, "quit")) and loop.quit())
        timer.start(50)
        QTimer.singleShot(120000, loop.quit)
        loop.exec_()
    except Exception:
        with open(os.path.join(QUIT, "ready"), "w") as f:
            f.write(traceback.format_exc())
    os._exit(0)
