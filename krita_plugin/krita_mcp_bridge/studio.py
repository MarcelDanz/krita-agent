# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 the authors of the krita-agent repository
"""Carry out the requests of the MCP server with Krita's scripting interface."""

import os
import time

from krita import InfoObject, Krita
from PyQt5.QtCore import QRect, Qt
from PyQt5.QtGui import QImage, QPainter
from PyQt5.QtWidgets import QApplication

from . import brushes, images, pen
from .curve import dense_stroke
from .errors import AgentError, require

VERSION = "0.1.0"
BRUSH_KEYS = ("preset_name", "size", "opacity", "flow", "blend_mode", "rotation", "eraser")
PRESET_PAUSE, SHORT_PAUSE, STROKE_PAUSE, VIEW_PAUSE = 180, 40, 100, 200


class Studio:
    """Each public method serves one request. Generators yield while Krita's event loop has to run."""

    METHODS = {
        "agent.ping": "ping", "document.create": "create", "document.open": "open", "document.save": "save",
        "document.export": "export", "document.close": "close", "document.info": "info",
        "canvas.observe": "observe", "color.set": "set_color", "color.sample": "sample_color",
        "brush.list_presets": "list_presets", "brush.get": "get_brush", "brush.set": "set_brush",
        "brush.preview": "preview_brush", "layer.list": "list_layers", "layer.create": "create_layer",
        "layer.select": "select_layer", "layer.update": "update_layer", "layer.reorder": "reorder_layer",
        "layer.delete": "delete_layer", "layer.import_image": "import_image", "layer.duplicate": "duplicate_layer",
        "layer.merge_down": "merge_down", "history.undo": "undo", "history.redo": "redo", "input.stroke": "stroke",
    }

    def call(self, method, params):
        require(method in self.METHODS, f"Unknown method {method!r}", -32601)
        if method != "agent.ping":
            blocker = QApplication.activeModalWidget() or QApplication.activePopupWidget()
            require(blocker is None, "A dialog or menu is open in Krita. Ask the user to close it.", -32004)
        result = getattr(self, self.METHODS[method])(params)
        if hasattr(result, "send"):
            result = yield from result
        if params.get("return_canvas"):
            result["canvas"] = images.observe(self.document())
        return result

    # Krita state

    def window(self):
        window = Krita.instance().activeWindow()
        require(window is not None, "Krita has no open window", -32004)
        return window

    def view(self):
        view = self.window().activeView()
        require(view is not None and view.document() is not None,
                "No document is open. Create or open one first.", -32004)
        return view

    def document(self):
        return self.view().document()

    def active_layer(self, doc):
        return doc.activeNode()

    def activate(self, doc, layer):
        doc.setActiveNode(layer)

    def wait_for_canvas(self, fit=False):
        """Wait until the active view has a usable canvas and return it."""
        for _ in range(50):
            canvas = pen.find_canvas(self.window())
            if canvas is not None and canvas.width() > 50 and canvas.height() > 50:
                break
            yield 100
        else:
            raise AgentError("Krita did not show a canvas. Ask the user to bring up the Krita window.", -32004)
        if fit:
            yield VIEW_PAUSE
            self.fit_view()
            yield VIEW_PAUSE
        return canvas

    def fit_view(self):
        action = Krita.instance().action("zoom_to_fit")
        if action is not None:
            action.trigger()

    # Documents

    def ping(self, p):
        view = Krita.instance().activeWindow()
        view = view.activeView() if view else None
        doc = view.document() if view else None
        return {"status": "ok", "plugin_version": VERSION, "krita_version": Krita.instance().version(),
                "document": self.document_info(doc) if doc else None}

    def document_info(self, doc):
        return {"name": doc.name(), "path": doc.fileName() or None, "width": doc.width(), "height": doc.height(),
                "resolution_ppi": doc.resolution(), "color": f"{doc.colorModel()} {doc.colorDepth()}",
                "modified": doc.modified(), "has_selection": doc.selection() is not None}

    def info(self, p):
        view = self.view()
        doc = view.document()
        return self.document_info(doc) | {"brush": brushes.current(view), "layers": self.layer_tree(doc)}

    def new_document(self, width, height, name, ppi, fill):
        doc = Krita.instance().createDocument(width, height, name, "RGBA", "U8", "", float(ppi))
        require(doc is not None, "Krita could not create the document")
        if fill != "#FFFFFF":
            self.fill(doc.topLevelNodes()[0], QRect(0, 0, width, height), fill)
        return doc

    @staticmethod
    def fill(layer, rect, color):
        rgb = (0, 0, 0) if color == "transparent" else tuple(int(color[i:i + 2], 16) for i in (5, 3, 1))
        pixel = bytes(rgb + (0 if color == "transparent" else 255,))
        for top in range(rect.top(), rect.bottom() + 1, 256):
            rows = min(256, rect.bottom() + 1 - top)
            layer.setPixelData(pixel * (rect.width() * rows), rect.x(), top, rect.width(), rows)

    def show(self, doc):
        self.window().addView(doc)
        yield from self.wait_for_canvas(fit=True)

    def create(self, p):
        doc = self.new_document(p["width"], p["height"], p["name"], p["resolution_ppi"], p["fill_color"].upper()
                                if p["fill_color"] != "transparent" else "transparent")
        doc.refreshProjection()
        yield from self.show(doc)
        return self.document_info(doc) | {"layers": self.layer_tree(doc)}

    def open(self, p):
        require(os.path.isfile(p["path"]), f"File not found: {p['path']}")
        app = Krita.instance()
        batch = app.batchmode()
        app.setBatchmode(True)
        try:
            doc = app.openDocument(p["path"])
        finally:
            app.setBatchmode(batch)
        require(doc is not None, "Krita could not open this file")
        yield from self.show(doc)
        return self.document_info(doc) | {"layers": self.layer_tree(doc)}

    @staticmethod
    def check_target(path, overwrite):
        require(os.path.isdir(os.path.dirname(path)), f"Folder not found: {os.path.dirname(path)}")
        require(overwrite or not os.path.exists(path), f"The file exists. Pass overwrite=true to replace it: {path}")

    def save(self, p):
        doc = self.document()
        own = doc.fileName()
        path = p.get("path") or own
        require(path and path.lower().endswith(".kra"), "This document has no .kra file yet. Supply a path.")
        same = bool(own) and os.path.exists(path) and os.path.exists(own) and os.path.samefile(path, own)
        self.check_target(path, p["overwrite"] or same)
        doc.waitForDone()
        doc.setBatchmode(True)
        try:
            ok = doc.saveAs(path)
        finally:
            doc.setBatchmode(False)
        require(ok and os.path.isfile(path), f"Krita could not save {path}")
        return {"ok": True, "path": path, "bytes": os.path.getsize(path)}

    def export(self, p):
        doc = self.document()
        path = p["path"]
        self.check_target(path, p["overwrite"])
        doc.waitForDone()
        if "layer_name" in p or "crop_rect" in p:
            layer = self.find(doc, p["layer_name"]) if "layer_name" in p else None
            image = images.read(doc, images.clip(doc, p.get("crop_rect")), layer)
            if not path.lower().endswith(".png"):
                image = self.on_white(image)
            ok = image.save(path)
        else:
            doc.setBatchmode(True)
            try:
                ok = doc.exportImage(path, InfoObject())
            finally:
                doc.setBatchmode(False)
        require(ok and os.path.isfile(path), f"Krita could not export {path}")
        return {"ok": True, "path": path, "bytes": os.path.getsize(path)}

    @staticmethod
    def on_white(image):
        flat = QImage(image.size(), QImage.Format_RGB32)
        flat.fill(Qt.white)
        painter = QPainter(flat)
        painter.drawImage(0, 0, image)
        painter.end()
        return flat

    def close(self, p):
        doc = self.document()
        require(p["force"] or not doc.modified(), "The document has unsaved changes. Save it, or pass force=true.", -32004)
        name = doc.name()
        self.discard(doc)
        yield VIEW_PAUSE
        return {"ok": True, "closed": name}

    @staticmethod
    def discard(doc):
        doc.waitForDone()
        doc.setModified(False)
        doc.close()

    # Looking

    def observe(self, p):
        doc = self.document()
        doc.waitForDone()
        layer = self.find(doc, p["layer_name"]) if "layer_name" in p else None
        return images.observe(doc, layer, p.get("crop_rect"), p["max_size"], p.get("view_scale"),
                              p["grid_step_px"] if p["show_grid"] else None)

    def set_color(self, p):
        view = self.view()
        if "foreground" in p:
            view.setForeGroundColor(brushes.managed(p["foreground"]))
        if "background" in p:
            view.setBackGroundColor(brushes.managed(p["background"]))
        yield SHORT_PAUSE
        return {"foreground": brushes.hex_of(view.foregroundColor()), "background": brushes.hex_of(view.backgroundColor())}

    def sample_color(self, p):
        view = self.view()
        doc = view.document()
        x, y, radius = p["x"], p["y"], p["radius"]
        require(0 <= x < doc.width() and 0 <= y < doc.height(), "The point is outside the canvas")
        doc.waitForDone()
        layer = self.find(doc, p["layer_name"]) if "layer_name" in p else None
        rect = QRect(x - radius, y - radius, 2 * radius + 1, 2 * radius + 1).intersected(
            QRect(0, 0, doc.width(), doc.height()))
        color, alpha = images.average_color(images.read(doc, rect, layer), x - rect.x(), y - rect.y(), radius)
        if p["set_foreground"]:
            require(color is not None, "The sampled area is fully transparent")
            view.setForeGroundColor(brushes.managed(color))
        return {"color": color, "alpha": alpha}

    # Brushes

    def list_presets(self, p):
        found = brushes.presets()
        query = p.get("query", "").casefold()
        names = sorted(name for name in found if query in name.casefold())
        return {"presets": [brushes.describe(name, found[name]) for name in names[:p["limit"]]], "matches": len(names)}

    def get_brush(self, p):
        return brushes.current(self.view())

    def set_brush(self, p):
        view = self.view()
        yield from self.apply_brush(view, p, reload=True)
        return brushes.current(view)

    def apply_brush(self, view, p, reload=False):
        """Apply brush parameters and return whether another preset was loaded."""
        changed = False
        name = p.get("preset_name")
        if name is not None:
            preset = brushes.presets().get(name)
            require(preset is not None, f"No brush preset is named {name!r}. Search with list_presets.")
            active = view.currentBrushPreset()
            changed = reload or active is None or active.name() != name
            if changed:
                view.setCurrentBrushPreset(preset)
                yield PRESET_PAUSE
        brushes.apply_values(view, p)
        yield SHORT_PAUSE
        return changed

    def ready_brush_tool(self, view):
        Krita.instance().action("KritaShape/KisToolBrush").trigger()
        # Despite its name and documentation, Krita uses pen pressure only when this is True.
        view.setDisablePressure(True)

    def preview_brush(self, p):
        window = self.window()
        previous = window.activeView()
        if previous is not None and previous.document() is None:
            previous = None
        doc = self.new_document(720, 420, "Brush preview", 300, "#F6F2E8")
        try:
            self.fill(doc.topLevelNodes()[0], QRect(300, 0, 120, 420), "#F0BE28")
            doc.refreshProjection()
            yield from self.show(doc)
            view = self.view()
            saved = brushes.snapshot(view)
            try:
                self.ready_brush_tool(view)
                yield from self.apply_brush(view, p)
                view.setForeGroundColor(brushes.managed(p.get("color", "#28509F")))
                yield SHORT_PAUSE
                for row, pressure in enumerate((0.3, 0.6, 1.0, None)):
                    points = [{"x": 70 + 145 * i, "y": 60 + 100 * row + (0, -18, 0, 18, 0)[i], "x_tilt": 0, "y_tilt": 0,
                               "pressure": (0.1, 0.6, 1.0, 0.6, 0.1)[i] if pressure is None else pressure} for i in range(5)]
                    canvas = yield from self.wait_for_canvas()
                    pen.draw_stroke(canvas, view, dense_stroke(points, 4))
                    yield STROKE_PAUSE
                doc.waitForDone()
                result = brushes.current(view) | images.observe(doc)
                result["rows"] = ["pressure 0.3", "pressure 0.6", "pressure 1.0", "pressure 0.1 to 1.0 to 0.1"]
            finally:
                brushes.restore(view, saved, "preset_name" in p)
            yield PRESET_PAUSE
        finally:
            self.discard(doc)
        if previous is not None:
            window.showView(previous)
        yield VIEW_PAUSE
        return result

    # Layers

    def children(self, node):
        """Return child layers from bottom to top, without masks."""
        return [child for child in node.childNodes() if child.type().endswith("layer")]

    def walk(self, node):
        for child in self.children(node):
            yield child
            yield from self.walk(child)

    def find(self, doc, name):
        layers = list(self.walk(doc.rootNode()))
        matches = [n for n in layers if n.uniqueId().toString() == name] or [n for n in layers if n.name() == name]
        require(matches, f"No layer is named {name!r}. Existing layers: {', '.join(n.name() for n in layers)}")
        require(len(matches) == 1, f"Several layers are named {name!r}. Use the id from layer_list.")
        return matches[0]

    def require_free_name(self, doc, name):
        require(all(n.name() != name for n in self.walk(doc.rootNode())), f"A layer named {name!r} already exists")

    def layer_info(self, node, active_id=None):
        identity = node.uniqueId().toString()
        info = {"name": node.name(), "id": identity, "type": node.type(), "visible": node.visible(),
                "opacity": round(node.opacity() / 255, 3), "blend_mode": node.blendingMode(), "locked": node.locked(),
                "alpha_locked": node.alphaLocked(), "inherit_alpha": node.inheritAlpha(), "active": identity == active_id}
        if node.type() == "grouplayer":
            info["layers"] = [self.layer_info(child, active_id) for child in reversed(self.children(node))]
        return info

    def layer_tree(self, doc):
        active = self.active_layer(doc)
        active_id = active.uniqueId().toString() if active else None
        return [self.layer_info(child, active_id) for child in reversed(self.children(doc.rootNode()))]

    def list_layers(self, p):
        return {"layers": self.layer_tree(self.document())}

    def finish_layer_change(self, doc, layer):
        doc.refreshProjection()
        doc.waitForDone()
        if layer is not None:
            self.activate(doc, layer)
        yield SHORT_PAUSE
        return {"ok": True, "layers": self.layer_tree(doc)}

    def insert(self, doc, node, placement, reference):
        """Add a layer that has no parent yet at the requested place."""
        root = doc.rootNode()
        if placement in ("top", "bottom") or reference is None:
            parent = root
            siblings = self.children(root)
            index = 0 if placement == "bottom" else len(siblings)
        elif placement == "inside":
            require(reference.type() == "grouplayer", f"{reference.name()!r} is not a group layer")
            parent = reference
            siblings = self.children(parent)
            index = len(siblings)
        else:
            parent = reference.parentNode()
            siblings = self.children(parent)
            ids = [n.uniqueId() for n in siblings]
            index = ids.index(reference.uniqueId()) + (placement == "above")
        below = siblings[index - 1] if index else None
        if below is not None:
            ok = parent.addChildNode(node, below)
        elif not siblings:
            ok = parent.addChildNode(node, None)
        else:
            # Krita cannot insert at the very bottom, so add above the lowest layer and swap the two.
            lowest = siblings[0]
            ok = parent.addChildNode(node, lowest) and lowest.remove() and parent.addChildNode(lowest, node)
        require(ok, "Krita could not place the layer")

    def reference(self, doc, p):
        return self.find(doc, p["reference_layer"]) if "reference_layer" in p else self.active_layer(doc)

    def create_layer(self, p):
        doc = self.document()
        self.require_free_name(doc, p["name"])
        reference = self.reference(doc, p)
        if p["layer_type"] == "group":
            layer = doc.createGroupLayer(p["name"])
        else:
            layer = doc.createNode(p["name"], "paintlayer")
        self.insert(doc, layer, p["placement"], reference)
        self.set_properties(layer, p)
        return (yield from self.finish_layer_change(doc, layer))

    @staticmethod
    def set_properties(layer, p):
        for key, setter in (("visible", layer.setVisible), ("locked", layer.setLocked),
                            ("alpha_locked", layer.setAlphaLocked), ("inherit_alpha", layer.setInheritAlpha),
                            ("blend_mode", layer.setBlendingMode)):
            if key in p:
                setter(p[key])
        if "opacity" in p:
            layer.setOpacity(round(p["opacity"] * 255))

    def select_layer(self, p):
        doc = self.document()
        self.activate(doc, self.find(doc, p["name"]))
        yield SHORT_PAUSE
        return {"ok": True, "layers": self.layer_tree(doc)}

    def update_layer(self, p):
        doc = self.document()
        layer = self.find(doc, p["name"])
        if "new_name" in p and p["new_name"] != layer.name():
            self.require_free_name(doc, p["new_name"])
            layer.setName(p["new_name"])
        self.set_properties(layer, p)
        doc.setModified(True)
        return (yield from self.finish_layer_change(doc, None))

    def reorder_layer(self, p):
        doc = self.document()
        layer = self.find(doc, p["name"])
        placement = p["placement"]
        parent = layer.parentNode()
        siblings = self.children(parent)
        index = [n.uniqueId() for n in siblings].index(layer.uniqueId())
        reference = None
        if placement in ("up", "down"):
            target = index + (1 if placement == "up" else -1)
            require(0 <= target < len(siblings), f"The layer cannot move {placement} any further")
            reference, placement = siblings[target], "above" if placement == "up" else "below"
        elif "reference_layer" in p:
            reference = self.find(doc, p["reference_layer"])
            inside = {n.uniqueId() for n in self.walk(layer)} | {layer.uniqueId()}
            require(reference.uniqueId() not in inside, "A layer cannot be placed relative to itself or its own content")
            require(placement != "inside" or reference.type() == "grouplayer", f"{reference.name()!r} is not a group layer")
        require(layer.remove(), "Krita could not move the layer")
        self.insert(doc, layer, placement, reference)
        return (yield from self.finish_layer_change(doc, layer))

    def delete_layer(self, p):
        doc = self.document()
        layer = self.find(doc, p["name"])
        inside = {n.uniqueId() for n in self.walk(layer)} | {layer.uniqueId()}
        rest = [n for n in self.walk(doc.rootNode()) if n.type() == "paintlayer" and n.uniqueId() not in inside]
        require(rest, "The last paint layer cannot be deleted")
        require(layer.remove(), "Krita could not delete the layer")
        return (yield from self.finish_layer_change(doc, rest[-1]))

    def import_image(self, p):
        doc = self.document()
        require(images.is_rgba8(doc), "Importing images needs an 8-bit RGBA document")
        require(os.path.isfile(p["path"]), f"File not found: {p['path']}")
        self.require_free_name(doc, p["name"])
        image = QImage(p["path"])
        require(not image.isNull(), "This file is not an image that can be read")
        x, y = p["x"], p["y"]
        if p["fit_canvas"]:
            image = image.scaled(doc.width(), doc.height(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
            x, y = (doc.width() - image.width()) // 2, (doc.height() - image.height()) // 2
        elif "width" in p:
            image = image.scaled(p["width"], p["height"], Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        reference = self.reference(doc, p)
        layer = doc.createNode(p["name"], "paintlayer")
        require(layer.setPixelData(images.pixel_bytes(image), x, y, image.width(), image.height()),
                "Krita could not store the image")
        self.insert(doc, layer, p["placement"], reference)
        self.set_properties(layer, p)
        return (yield from self.finish_layer_change(doc, layer))

    def duplicate_layer(self, p):
        doc = self.document()
        layer = self.find(doc, p["name"])
        names = {n.name() for n in self.walk(doc.rootNode())}
        name = p.get("new_name")
        if name is None:
            base = f"{layer.name()} copy"
            name = next(c for c in [base] + [f"{base} {i}" for i in range(2, len(names) + 3)] if c not in names)
        require(name not in names, f"A layer named {name!r} already exists")
        copy = layer.duplicate()
        copy.setName(name)
        self.insert(doc, copy, "above", layer)
        return (yield from self.finish_layer_change(doc, copy))

    def merge_down(self, p):
        doc = self.document()
        layer = self.find(doc, p["name"])
        parent = layer.parentNode()
        siblings = self.children(parent)
        index = [n.uniqueId() for n in siblings].index(layer.uniqueId())
        require(index > 0, "There is no layer below this one")
        below = siblings[index - 1]
        require(below.type() == "paintlayer" and not below.locked(), f"{below.name()!r} is not an unlocked paint layer")
        count, name = len(siblings), below.name()
        layer.mergeDown()
        doc.waitForDone()
        yield STROKE_PAUSE
        siblings = self.children(parent)
        require(len(siblings) == count - 1, "Krita did not merge the layers")
        siblings[index - 1].setName(name)
        return (yield from self.finish_layer_change(doc, siblings[index - 1]))

    # Painting

    def undo(self, p):
        return (yield from self.history("edit_undo", "undone", p["steps"]))

    def redo(self, p):
        return (yield from self.history("edit_redo", "redone", p["steps"]))

    def history(self, action_name, label, steps):
        doc = self.document()
        done = 0
        for _ in range(steps):
            action = Krita.instance().action(action_name)
            if action is None or not action.isEnabled():
                break
            action.trigger()
            done += 1
            yield SHORT_PAUSE
            doc.waitForDone()
        yield STROKE_PAUSE
        doc.waitForDone()
        return {label: done}

    def require_paintable(self, layer):
        require(layer is not None and layer.type() == "paintlayer", "Select a paint layer first")
        node = layer
        while node is not None and node.parentNode() is not None:
            require(node.visible(), f"Layer {node.name()!r} is hidden. Krita does not paint on hidden layers.")
            require(not node.locked(), f"Layer {node.name()!r} is locked")
            node = node.parentNode()

    def stroke(self, p):
        view = self.view()
        doc = view.document()
        previous = self.active_layer(doc)
        layer = self.find(doc, p["target_layer"]) if "target_layer" in p else previous
        self.require_paintable(layer)
        saved = brushes.snapshot(view)
        temporary = any(key in p for key in BRUSH_KEYS) or "color" in p
        changed = False
        canvas = yield from self.wait_for_canvas()
        switch = previous is None or layer.uniqueId() != previous.uniqueId()
        if switch:
            self.activate(doc, layer)
            yield SHORT_PAUSE
        try:
            self.ready_brush_tool(view)
            active = saved["preset"].name() if saved["preset"] else None
            changed = p.get("preset_name", active) != active
            yield from self.apply_brush(view, p)
            if "color" in p:
                view.setForeGroundColor(brushes.managed(p["color"]))
                yield SHORT_PAUSE
            size = view.brushSize()
            samples = dense_stroke(p["points"], max(1.5, min(size / 8, 8)), p["smooth"], p["taper_start"], p["taper_end"])
            area = self.affected(doc, samples, size)
            require(not area.isEmpty(), "The stroke is outside the canvas")
            if not pen.fits_on_screen(canvas, view, samples):
                self.fit_view()
                yield VIEW_PAUSE
            before = bytes(layer.pixelData(area.x(), area.y(), area.width(), area.height()))
            started = time.monotonic()
            pen.draw_stroke(canvas, view, samples)
            yield STROKE_PAUSE
            doc.waitForDone()
            after = bytes(layer.pixelData(area.x(), area.y(), area.width(), area.height()))
            result = {"painted": before != after, "layer": layer.name(), "samples": len(samples),
                      "ms": round((time.monotonic() - started) * 1000)}
        finally:
            if temporary:
                brushes.restore(view, saved, changed)
            if switch and previous is not None:
                self.activate(doc, previous)
        if temporary:
            yield PRESET_PAUSE if changed else SHORT_PAUSE
        return result

    @staticmethod
    def affected(doc, samples, size):
        margin = int(size) + 20
        xs, ys = [s[0] for s in samples], [s[1] for s in samples]
        left, top = int(min(xs)) - margin, int(min(ys)) - margin
        return QRect(left, top, int(max(xs)) + margin - left, int(max(ys)) + margin - top).intersected(
            QRect(0, 0, doc.width(), doc.height()))
