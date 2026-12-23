# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 the authors of the krita-agent repository
"""Runs every tool through the MCP server and the plugin inside a hidden Krita with a temporary profile."""

import base64
import os
import shutil
import socket
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from .support import ROOT, Mcp

RUNNER = Path(os.environ.get("KRITARUNNER", "/Applications/krita.app/Contents/MacOS/kritarunner"))


def names(layers):
    return [layer["name"] for layer in layers]


@unittest.skipUnless(RUNNER.is_file(), "kritarunner was not found. Set KRITARUNNER.")
class KritaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = Path(tempfile.mkdtemp(prefix="krita-mcp-"))
        cls.addClassCleanup(shutil.rmtree, cls.home, True)
        scripts = cls.home / "Library/Application Support/kritarunner/pykrita"
        shutil.copytree(ROOT / "krita_plugin", scripts)
        shutil.copy(ROOT / "tests/krita_driver.py", scripts)
        with socket.create_server(("127.0.0.1", 0)) as probe:
            cls.port = probe.getsockname()[1]
        env = os.environ | {"HOME": str(cls.home), "CFFIXED_USER_HOME": str(cls.home), "QT_QPA_PLATFORM": "offscreen",
                            "KRITA_MCP_PORT": str(cls.port), "KRITA_MCP_TEST_DIR": str(cls.home),
                            "PYTHONDONTWRITEBYTECODE": "1"}
        cls.log = open(cls.home / "log", "w+")
        cls.addClassCleanup(cls.log.close)
        cls.krita = subprocess.Popen([RUNNER, "-s", "krita_driver", "-f", "main"], env=env, stdout=cls.log,
                                     stderr=subprocess.STDOUT)
        cls.addClassCleanup(cls.stop)
        ready = cls.home / "ready"
        deadline = time.monotonic() + 45
        while not (ready.exists() and ready.read_text()):
            if cls.krita.poll() is not None or time.monotonic() > deadline:
                raise RuntimeError("Krita did not start:\n" + (cls.home / "log").read_text()[-3000:])
            time.sleep(0.1)
        if ready.read_text() != "ok":
            raise RuntimeError(ready.read_text())
        cls.mcp = Mcp(cls.port)
        cls.addClassCleanup(cls.mcp.close)
        cls.mcp.initialize()

    @classmethod
    def stop(cls):
        (cls.home / "quit").touch()
        try:
            cls.krita.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.krita.kill()
            cls.krita.wait()

    def setUp(self):
        self.tool = self.mcp.tool
        self.tool("doc_create", width=400, height=300, name="Test", fill_color="#F0E0D0")
        self.addCleanup(self.tool, "doc_close", force=True)

    def fails(self, pattern, name, /, **arguments):
        with self.assertRaisesRegex(AssertionError, pattern):
            self.tool(name, **arguments)

    def color(self, x, y, **more):
        return self.tool("sample_color", x=x, y=y, **more)[0]["color"]

    def test_status_and_document(self):
        info = self.tool("ping")[0]
        self.assertEqual(info["status"], "ok")
        info = self.tool("doc_info")[0]
        self.assertEqual((info["width"], info["height"], names(info["layers"])), (400, 300, ["Background"]))
        self.assertEqual(self.color(5, 5), "#F0E0D0")
        self.fails("outside", "sample_color", x=400, y=5)

    def test_observe(self):
        data, (image,) = self.tool("observe_canvas", max_size=200, show_grid=True)
        self.assertEqual((data["width"], data["height"], data["scale"]), (200, 150, 0.5))
        self.assertTrue(base64.b64decode(image["data"]).startswith(b"\x89PNG"))
        data, _ = self.tool("observe_canvas", crop_rect={"x": 390, "y": 10, "width": 50, "height": 20}, view_scale=4)
        self.assertEqual((data["origin_x"], data["width"], data["height"]), (390, 40, 80))
        self.fails("outside", "observe_canvas", crop_rect={"x": 900, "y": 10, "width": 50, "height": 20})

    def test_stroke_and_colors(self):
        self.tool("layer_create", name="Paint")
        self.tool("set_color", foreground="#204080")
        result, images = self.tool("stroke", points=[{"x": 50, "y": 150}, {"x": 350, "y": 150}], size=30, return_canvas=True)
        self.assertTrue(result["painted"])
        self.assertEqual((result["layer"], len(images)), ("Paint", 1))
        self.assertEqual(self.color(200, 150), "#204080")
        self.assertIsNone(self.color(200, 20, layer_name="Paint"))
        self.tool("stroke", points=[{"x": 200, "y": 50}], color="#FF0000", target_layer="Background")
        self.assertEqual(self.color(200, 50, set_foreground=True), "#FF0000")
        self.assertEqual(self.tool("get_brush")[0]["foreground"], "#FF0000")
        self.assertFalse(self.tool("stroke", points=[{"x": 5, "y": 5, "pressure": 0}])[0]["painted"])
        self.fails("outside", "stroke", points=[{"x": 5000, "y": 5}])
        self.tool("layer_update", name="Paint", visible=False)
        self.fails("hidden", "stroke", points=[{"x": 5, "y": 5}])

    def test_brushes(self):
        found = self.tool("list_presets", query="dry bristles")[0]
        self.assertEqual(found["presets"][0]["name"], "g) Dry Bristles")
        self.assertIn("Opacity", found["presets"][0]["responds_to"]["pressure"])
        tilted = self.tool("list_presets", query="tilted")[0]["presets"][0]
        self.assertEqual(tilted["responds_to"]["tilt"], ["Rotation", "Size"])
        self.assertGreater(len(self.tool("list_presets", limit=500)[0]["presets"]), 100)
        brush = self.tool("set_brush", preset_name="i) Wet Paint", size=60, opacity=0.5)[0]
        self.assertEqual((brush["name"], brush["engine"], brush["size"]), ("i) Wet Paint", "colorsmudge", 60))
        self.tool("stroke", points=[{"x": 50, "y": 50}], preset_name="d) Ink-3 Gpen", size=5)
        after = self.tool("get_brush")[0]
        self.assertEqual(after, brush)
        preview, images = self.tool("brush_preview", preset_name="g) Dry Bristles", size=50, color="#A03020")
        self.assertEqual((preview["name"], len(images)), ("g) Dry Bristles", 1))
        self.assertEqual(self.tool("get_brush")[0], brush)
        self.assertEqual(self.tool("doc_info")[0]["name"], "Test")
        self.fails("No brush preset", "set_brush", preset_name="Nope")

    def test_layers(self):
        self.tool("layer_create", name="A")
        self.tool("layer_create", name="B")
        self.assertEqual(names(self.tool("layer_create", name="Low", placement="bottom")[0]["layers"]),
                         ["B", "A", "Background", "Low"])
        self.assertEqual(names(self.tool("layer_create", name="Mid", placement="below", reference_layer="B")[0]["layers"]),
                         ["B", "Mid", "A", "Background", "Low"])
        self.fails("already exists", "layer_create", name="A")
        self.tool("layer_create", name="G", layer_type="group", placement="top")
        tree = self.tool("layer_reorder", name="A", placement="inside", reference_layer="G")[0]["layers"]
        self.assertEqual((names(tree), names(tree[0]["layers"])), (["G", "B", "Mid", "Background", "Low"], ["A"]))
        self.fails("own content", "layer_reorder", name="G", placement="above", reference_layer="A")
        self.assertEqual(names(self.tool("layer_reorder", name="Low", placement="up")[0]["layers"])[-2:], ["Low", "Background"])
        self.fails("any further", "layer_reorder", name="Background", placement="down")
        self.assertEqual(names(self.tool("layer_reorder", name="B", placement="bottom")[0]["layers"])[-1], "B")
        tree = self.tool("layer_update", name="Mid", new_name="M", opacity=0.5, blend_mode="multiply", alpha_locked=True)[0]
        middle = next(layer for layer in tree["layers"] if layer["name"] == "M")
        self.assertEqual((middle["opacity"], middle["blend_mode"], middle["alpha_locked"]), (0.502, "multiply", True))
        self.assertIn("M copy", names(self.tool("layer_duplicate", name="M")[0]["layers"]))
        self.assertNotIn("G", names(self.tool("layer_delete", name="G")[0]["layers"]))
        active = [layer["name"] for layer in self.tool("layer_select", name=middle["id"])[0]["layers"] if layer["active"]]
        self.assertEqual(active, ["M"])
        self.fails("No layer is named", "layer_select", name="Nope")

    def test_merge_and_last_layer(self):
        self.fails("last paint layer", "layer_delete", name="Background")
        self.fails("no layer below", "layer_merge_down", name="Background")
        self.tool("layer_create", name="Top")
        self.tool("stroke", points=[{"x": 100, "y": 100}], color="#00FF00")
        layers = self.tool("layer_merge_down", name="Top")[0]["layers"]
        self.assertEqual(names(layers), ["Background"])
        self.assertEqual(self.color(100, 100, layer_name="Background"), "#00FF00")

    def test_files(self):
        folder = str(self.home)
        self.tool("stroke", points=[{"x": 100, "y": 100}], color="#0000FF")
        self.fails("unsaved changes", "doc_close")
        self.assertGreater(self.tool("doc_save", path=folder + "/a.kra")[0]["bytes"], 1000)
        self.assertFalse(self.tool("doc_info")[0]["modified"])
        self.assertEqual(self.tool("doc_save")[0]["path"], folder + "/a.kra")
        for name in ("a.png", "a.jpg"):
            self.assertGreater(self.tool("export", path=f"{folder}/{name}")[0]["bytes"], 100)
        self.fails("file exists", "export", path=folder + "/a.png")
        region = {"x": 90, "y": 90, "width": 20, "height": 20}
        self.tool("export", path=folder + "/crop.png", crop_rect=region, layer_name="Background")
        layers = self.tool("layer_import_image", path=folder + "/crop.png", name="Copy", x=300, y=200)[0]["layers"]
        self.assertEqual(names(layers), ["Copy", "Background"])
        self.assertEqual(self.color(310, 210), "#0000FF")
        self.tool("layer_import_image", path=folder + "/crop.png", name="Big", fit_canvas=True)
        opened = self.tool("doc_open", path=folder + "/a.kra")[0]
        self.assertEqual((opened["width"], names(opened["layers"])), (400, ["Background"]))
        self.assertEqual(self.color(100, 100), "#0000FF")
        self.tool("doc_close", force=True)
        self.fails("not found", "doc_open", path=folder + "/missing.kra")

    def test_history_reports_when_there_is_nothing_to_undo(self):
        self.assertEqual(self.tool("undo", steps=3)[0], {"undone": 0})
        self.assertEqual(self.tool("redo")[0], {"redone": 0})

    def test_web_pages_cannot_send_commands(self):
        body = b'{"jsonrpc":"2.0","id":1,"method":"layer.create","params":{"name":"Evil"}}\n'
        with socket.create_connection(("127.0.0.1", self.port), timeout=5) as web:
            web.sendall(b"POST / HTTP/1.1\r\nHost: localhost\r\n\r\n" + body)
            answer = b""
            while chunk := web.recv(4096):
                answer += chunk
        self.assertEqual(answer.count(b"\n"), 1)
        self.assertIn(b"-32600", answer)
        self.assertEqual(names(self.tool("layer_list")[0]["layers"]), ["Background"])
