# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 the authors of the krita-agent repository
"""Loopback JSON-RPC server that runs one request at a time on Krita's main thread."""

import json
import traceback
from collections import deque

from PyQt5.QtCore import QObject, QTimer
from PyQt5.QtNetwork import QAbstractSocket, QHostAddress, QTcpServer

from .errors import AgentError

DEFAULT_PORT = 47113
MAX_REQUEST = 8 * 1024 * 1024


class RpcServer(QObject):
    """Reads one JSON object per line. Handlers may be generators that yield pauses in milliseconds."""

    def __init__(self, handlers, parent=None):
        super().__init__(parent)
        self.handlers = handlers
        self.queue = deque()
        self.busy = False
        self.buffers = {}
        self.error = ""
        self.tcp = QTcpServer(self)
        self.tcp.newConnection.connect(self._accept)

    def start(self, port=DEFAULT_PORT):
        if self.tcp.isListening():
            return True
        ok = self.tcp.listen(QHostAddress(QHostAddress.LocalHost), port)
        self.error = "" if ok else f"Port {port} is not available: {self.tcp.errorString()}"
        return ok

    def stop(self):
        self.tcp.close()
        self.queue.clear()

    def listening(self):
        return self.tcp.isListening()

    def status(self):
        if self.listening():
            return f"Ready. Listening on 127.0.0.1:{self.tcp.serverPort()}."
        return "Not accepting connections. " + self.error

    # An exception that leaves a PyQt5 slot ends the application, so every slot below catches its own.

    def _accept(self):
        while self.tcp.hasPendingConnections():
            socket = self.tcp.nextPendingConnection()
            self.buffers[socket] = bytearray()
            socket.readyRead.connect(lambda s=socket: self._read(s))
            socket.disconnected.connect(lambda s=socket: self._forget(s))
            self._read(socket)

    def _forget(self, socket):
        self.buffers.pop(socket, None)
        socket.deleteLater()

    def _read(self, socket):
        buffer = self.buffers.get(socket)
        if buffer is None:
            return
        buffer.extend(bytes(socket.readAll()))
        while b"\n" in buffer:
            line, _, rest = bytes(buffer).partition(b"\n")
            buffer[:] = rest
            try:
                request = json.loads(line.decode("utf-8"))
                valid = (isinstance(request, dict) and request.get("jsonrpc") == "2.0"
                         and isinstance(request.get("method"), str) and isinstance(request.get("params"), dict)
                         and type(request.get("id")) in (int, str))
            except (ValueError, RecursionError):
                valid = False
            if not valid:
                # Hang up at the first bad line. This also keeps web pages out, since HTTP headers come first.
                self._reject(socket)
                return
            self.queue.append((socket, request))
        if len(buffer) > MAX_REQUEST:
            self._reject(socket)
            return
        self._next()

    def _reject(self, socket):
        self.buffers.pop(socket, None)
        self._send(socket, None, {"error": {"code": -32600, "message": "Expected a JSON-RPC 2.0 request"}})
        socket.disconnectFromHost()

    def _send(self, socket, request_id, body):
        try:
            if socket.state() == QAbstractSocket.ConnectedState:
                reply = {"jsonrpc": "2.0", "id": request_id} | body
                socket.write(json.dumps(reply, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n")
                socket.flush()
        except RuntimeError:
            pass  # Qt already deleted the socket.

    def _next(self):
        while self.queue and not self.busy:
            socket, request = self.queue.popleft()
            if socket not in self.buffers:
                continue  # The client gave up before its turn. Do not paint for nobody.
            self.busy = True
            self._run(socket, request, self._steps(request["method"], request["params"]))

    def _steps(self, method, params):
        result = self.handlers.call(method, params)
        if hasattr(result, "send"):
            result = yield from result
        return result

    def _run(self, socket, request, steps):
        try:
            pause = next(steps)
        except StopIteration as done:
            self._finish(socket, request, {"result": done.value})
        except AgentError as exc:
            self._finish(socket, request, {"error": {"code": exc.code, "message": str(exc)}})
        except Exception as exc:
            traceback.print_exc()
            self._finish(socket, request, {"error": {"code": -32603, "message": f"{type(exc).__name__}: {exc}"}})
        else:
            QTimer.singleShot(int(pause), lambda: self._run(socket, request, steps))

    def _finish(self, socket, request, body):
        self._send(socket, request["id"], body)
        self.busy = False
        QTimer.singleShot(0, self._next)
