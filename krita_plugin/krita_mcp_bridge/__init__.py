# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 the authors of the krita-agent repository
"""Krita plugin that paints on request of the Krita MCP server."""

from krita import Extension, Krita
from PyQt5.QtWidgets import QMessageBox

from .server import DEFAULT_PORT, RpcServer
from .studio import Studio


class KritaMcpBridge(Extension):
    def __init__(self, parent):
        super().__init__(parent)
        self.server = RpcServer(Studio(), self)

    def setup(self):
        self.start()

    def start(self):
        raw = Krita.instance().readSetting("krita_mcp_bridge", "port", str(DEFAULT_PORT))
        self.server.start(int(raw) if raw.isdecimal() else DEFAULT_PORT)

    def createActions(self, window):
        accept = window.createAction("krita_mcp_accept", "Krita MCP: accept connections", "tools/scripts")
        accept.setCheckable(True)
        accept.setChecked(self.server.listening())
        accept.toggled.connect(self.toggle)
        status = window.createAction("krita_mcp_status", "Krita MCP: status", "tools/scripts")
        status.triggered.connect(self.show_status)

    def toggle(self, enabled):
        if enabled:
            self.start()
        else:
            self.server.stop()

    def show_status(self):
        QMessageBox.information(None, "Krita MCP", self.server.status())


Krita.instance().addExtension(KritaMcpBridge(Krita.instance()))
