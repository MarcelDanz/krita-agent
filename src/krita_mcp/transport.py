# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 VVittgenstein (krita-mcp)
# Copyright (C) 2026 the authors of the krita-agent repository
# Modified in the krita-agent repository in December 2026. See NOTICE.md.
"""One request per loopback connection, with a single deadline across all I/O."""

import itertools
import socket
import time

from .config import Config
from .protocol import ProtocolError, RpcError, frame, loads

CHUNK = 65536


class KritaUnavailable(ConnectionError):
    """No plugin accepted the connection."""


def remaining(deadline: float) -> float:
    value = deadline - time.monotonic()
    if value <= 0:
        raise TimeoutError("Krita did not answer in time. It may still finish the operation, "
                           "so look at the canvas before repeating it.")
    return value


def exchange(port: int, request: bytes, deadline: float) -> bytes:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(remaining(deadline))
        try:
            sock.connect(("127.0.0.1", port))
        except (ConnectionRefusedError, TimeoutError) as exc:
            raise KritaUnavailable(
                f"Krita is not reachable on port {port}. Ask the user to open Krita and to check that the "
                "Krita MCP Bridge plugin is enabled.") from exc
        data = bytearray()
        try:
            sock.sendall(request)
            while not data.endswith(b"\n"):
                sock.settimeout(remaining(deadline))
                chunk = sock.recv(CHUNK)
                if not chunk:
                    raise ProtocolError("Krita closed the connection before it answered")
                data.extend(chunk)
        except TimeoutError:
            remaining(time.monotonic() - 1)
        if data.find(b"\n") != len(data) - 1:
            raise ProtocolError("Unexpected bytes following the response")
        return bytes(data[:-1])


class KritaClient:
    def __init__(self, config: Config | None = None):
        self.config = config or Config.load()
        self._ids = itertools.count(1)

    def call(self, method: str, params: dict) -> dict:
        request_id = next(self._ids)
        request = frame({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params})
        response = exchange(self.config.port, request, time.monotonic() + self.config.timeout)
        try:
            reply = loads(response)
        except ValueError as exc:
            raise ProtocolError(f"Invalid JSON response: {exc}") from exc
        if not isinstance(reply, dict) or reply.get("jsonrpc") != "2.0" or ("error" in reply) == ("result" in reply):
            raise ProtocolError("Expected a JSON-RPC 2.0 response with a result or an error")
        if "error" in reply:
            error = reply["error"]
            if (not isinstance(error, dict) or type(error.get("code")) is not int
                    or not isinstance(error.get("message"), str)):
                raise ProtocolError("Malformed error from Krita")
            raise RpcError(error["code"], error["message"])
        if reply.get("id") != request_id:
            raise ProtocolError("Response id does not match request id")
        if not isinstance(reply["result"], dict):
            raise ProtocolError("The result from Krita must be an object")
        return reply["result"]
