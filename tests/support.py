# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 the authors of the krita-agent repository
"""MCP client over stdio for the tests."""

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class Mcp:
    def __init__(self, port):
        env = os.environ | {"PYTHONPATH": str(ROOT / "src"), "PYTHONDONTWRITEBYTECODE": "1", "KRITA_MCP_PORT": str(port)}
        self.process = subprocess.Popen([sys.executable, "-m", "krita_mcp.mcp_server"], env=env,
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.count = 0

    def raw(self, data):
        self.process.stdin.write(data)
        self.process.stdin.flush()

    def request(self, method, params=None):
        self.count += 1
        self.raw(json.dumps({"jsonrpc": "2.0", "id": self.count, "method": method, "params": params or {}}).encode() + b"\n")
        return json.loads(self.process.stdout.readline())

    def initialize(self):
        reply = self.request("initialize", {"protocolVersion": "2025-03-26", "capabilities": {},
                                            "clientInfo": {"name": "test", "version": "1"}})
        self.raw(b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
        return reply["result"]

    def tool(self, name, /, **arguments):
        """Return (data, images), or raise AssertionError with the message of a failed call."""
        reply = self.request("tools/call", {"name": "krita_" + name, "arguments": arguments})
        if "error" in reply:
            raise AssertionError(reply["error"]["message"])
        text, *images = reply["result"]["content"]
        data = json.loads(text["text"])
        if reply["result"]["isError"]:
            raise AssertionError(data["error"]["message"])
        return data, images

    def close(self):
        self.process.stdin.close()
        self.process.wait(timeout=5)
        self.process.stdout.close()
