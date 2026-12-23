# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 the authors of the krita-agent repository
import json
import socket
import threading
import unittest
from contextlib import closing
from pathlib import Path

from krita_mcp.config import Config
from krita_mcp.mcp_server import mcp_content
from krita_mcp.models import TOOLS
from krita_mcp.protocol import ProtocolError, RpcError
from krita_mcp.transport import KritaClient, KritaUnavailable
from krita_mcp.validation import validate_params

from .support import Mcp


class ValidationTests(unittest.TestCase):
    def test_defaults_are_filled_in(self):
        result = validate_params("input.stroke", {"points": [{"x": 1, "y": 2.5}]})
        self.assertEqual(result["points"], [{"x": 1, "y": 2.5, "pressure": 0.7, "x_tilt": 0, "y_tilt": 0}])
        self.assertIs(result["smooth"], True)

    def test_paths(self):
        self.assertEqual(validate_params("document.save", {"path": "~/a.kra"})["path"], str(Path.home() / "a.kra"))
        for method, path in (("document.save", "a.kra"), ("document.save", "/a.png"), ("document.export", "/a.kra")):
            with self.assertRaises(ValueError):
                validate_params(method, {"path": path})

    def test_bad_arguments(self):
        point = {"x": 1, "y": 1}
        for method, params in (
                ("input.stroke", {"points": []}), ("input.stroke", {"points": [point | {"pressure": 2}]}),
                ("input.stroke", {"points": [point], "colour": "#000000"}), ("input.stroke", {"points": [point], "size": True}),
                ("input.stroke", {"points": [point], "color": "red"}), ("color.set", {}), ("brush.set", {}),
                ("layer.update", {"name": "A"}), ("layer.create", {"name": "A", "placement": "inside"}),
                ("layer.reorder", {"name": "A", "placement": "above"}), ("document.create", {"width": 10}),
                ("layer.import_image", {"path": "/a.png", "name": "A", "width": 5})):
            with self.subTest(method=method, params=params), self.assertRaises(ValueError):
                validate_params(method, params)

    def test_images_become_mcp_content(self):
        image = {"mimeType": "image/png", "base64": "YQ==", "scale": 1}
        for result in (image, {"ok": True, "canvas": image}):
            text, picture = mcp_content(result)
            self.assertEqual(picture, {"type": "image", "mimeType": "image/png", "data": "YQ=="})
            self.assertNotIn("base64", text["text"])


class ProtocolTests(unittest.TestCase):
    def test_handshake_tools_and_errors(self):
        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.1", 0))
                port = probe.getsockname()[1]
            except PermissionError:
                port = 1
        with closing(Mcp(port)) as mcp:
            self.assertIn("error", mcp.request("tools/list"))
            self.assertIn("krita_ping", mcp.initialize()["instructions"])
            tools = mcp.request("tools/list")["result"]["tools"]
            self.assertEqual([t["name"] for t in tools], list(TOOLS))
            self.assertEqual(mcp.request("tools/call", {"name": "krita_launch"})["error"]["code"], -32602)
            mcp.raw(b"not json\n")
            self.assertEqual(json.loads(mcp.process.stdout.readline())["error"]["code"], -32700)
            with self.assertRaisesRegex(AssertionError, "not permitted|open Krita"):
                mcp.tool("ping")


class TransportTests(unittest.TestCase):
    def reply(self, data, timeout=2):
        with socket.create_server(("127.0.0.1", 0)) as listener:
            def serve():
                peer, _ = listener.accept()
                with peer:
                    peer.recv(65536)
                    if data is None:
                        peer.recv(1)
                    else:
                        peer.sendall(data)
            thread = threading.Thread(target=serve)
            thread.start()
            try:
                return KritaClient(Config(listener.getsockname()[1], timeout)).call("agent.ping", {})
            finally:
                thread.join()

    def test_replies(self):
        self.assertEqual(self.reply(b'{"jsonrpc":"2.0","id":1,"result":{"a":1}}\n'), {"a": 1})
        with self.assertRaises(RpcError):
            self.reply(b'{"jsonrpc":"2.0","id":1,"error":{"code":-32003,"message":"no"}}\n')
        for bad in (b"", b"{}\n", b'{"jsonrpc":"2.0","id":9,"result":{}}\n', b'{"jsonrpc":"2.0","id":1,"result":{}}\nx'):
            with self.subTest(bad=bad), self.assertRaises(ProtocolError):
                self.reply(bad)

    def test_silence_times_out(self):
        with self.assertRaisesRegex(TimeoutError, "look at the canvas"):
            self.reply(None, timeout=0.2)

    def test_closed_port(self):
        with socket.create_server(("127.0.0.1", 0)) as listener:
            port = listener.getsockname()[1]
        with self.assertRaisesRegex(KritaUnavailable, "open Krita"):
            KritaClient(Config(port)).call("agent.ping", {})
