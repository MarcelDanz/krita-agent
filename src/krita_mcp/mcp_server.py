# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 VVittgenstein (krita-mcp)
# Copyright (C) 2026 the authors of the krita-agent repository
# Modified in the krita-agent repository in December 2026. See NOTICE.md.
"""MCP stdio service for the Krita tools and native canvas images."""

import argparse
import json
import sys

from . import __version__
from .config import Config, add_connection_options
from .models import INSTRUCTIONS, TOOLS
from .protocol import ProtocolError, RpcError, diagnostic, frame, loads
from .transport import KritaClient
from .validation import validate_params

VERSIONS = ("2025-03-26", "2024-11-05")


def error_reply(request_id, code, message):
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def mcp_content(result):
    """Turn PNG data in a result into an MCP image and keep the rest as JSON text."""
    images = []

    def strip(value):
        if "base64" not in value:
            return value
        if value.get("mimeType") != "image/png" or not isinstance(value["base64"], str):
            raise ProtocolError("Invalid image from Krita")
        images.append({"type": "image", "mimeType": "image/png", "data": value["base64"]})
        return {k: v for k, v in value.items() if k != "base64"}

    metadata = strip(result)
    if isinstance(metadata.get("canvas"), dict):
        metadata = metadata | {"canvas": strip(metadata["canvas"])}
    return [{"type": "text", "text": json.dumps(metadata, ensure_ascii=False, allow_nan=False)}, *images]


class Server:
    def __init__(self, config):
        self.client = KritaClient(config)
        self.version = None
        self.initialized = False

    def _request(self, method, params):
        if method == "initialize":
            version = params.get("protocolVersion")
            info = params.get("clientInfo")
            if (not isinstance(version, str) or not isinstance(params.get("capabilities"), dict)
                    or not isinstance(info, dict) or not isinstance(info.get("name"), str)
                    or not isinstance(info.get("version"), str)):
                raise RpcError(-32602, "Expected protocolVersion, capabilities and clientInfo with name and version")
            if self.version is not None:
                raise RpcError(-32600, "This connection has already negotiated initialization")
            self.version = version if version in VERSIONS else VERSIONS[0]
            return {"protocolVersion": self.version, "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": "krita-mcp", "version": __version__}, "instructions": INSTRUCTIONS}
        if method == "ping":
            return {}
        if not self.initialized:
            raise RpcError(-32002, "Complete MCP initialization before calling tools")
        if method == "tools/list":
            if params.get("cursor") is not None:
                raise RpcError(-32602, "Unknown tools/list cursor")
            return {"tools": [{"name": spec.name, "description": spec.description, "inputSchema": spec.schema}
                              for _, spec in TOOLS.values()]}
        if method != "tools/call":
            raise RpcError(-32601, f"Unknown MCP method {method!r}")
        name = params.get("name")
        if not isinstance(name, str) or name not in TOOLS:
            raise RpcError(-32602, f"Unknown tool {name!r}")
        arguments = params.get("arguments", {})
        if not isinstance(arguments, dict):
            raise RpcError(-32602, "Tool arguments must be an object")
        rpc_method, _ = TOOLS[name]
        try:
            arguments = validate_params(rpc_method, arguments)
        except ValueError as exc:
            raise RpcError(-32602, str(exc)) from exc
        try:
            return {"content": mcp_content(self.client.call(rpc_method, arguments)), "isError": False}
        except (RpcError, OSError, ProtocolError) as exc:
            message = json.dumps({"error": diagnostic(exc)}, ensure_ascii=False)
            return {"content": [{"type": "text", "text": message}], "isError": True}

    def handle(self, message):
        if isinstance(message, list):
            if not message or self.version != "2025-03-26":
                return error_reply(None, -32600, "Batch requires an initialized 2025-03-26 connection")
            replies = [self._message(item) for item in message]
            return [reply for reply in replies if reply is not None] or None
        return self._message(message)

    def _message(self, message):
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            return error_reply(None, -32600, "Expected a JSON-RPC 2.0 object")
        request_id = message.get("id")
        if "id" in message and type(request_id) not in (int, str):
            return error_reply(None, -32600, "MCP request id must be an integer or string")
        method = message.get("method")
        if not isinstance(method, str):
            if "id" in message and ("result" in message) != ("error" in message):
                return None
            return error_reply(request_id, -32600, "Expected a method name")
        params = message.get("params", {})
        if "id" not in message:
            if method == "notifications/initialized" and self.version is not None and isinstance(params, dict):
                self.initialized = True
            return None
        if not isinstance(params, dict):
            return error_reply(request_id, -32602, "MCP params must be an object")
        try:
            return {"jsonrpc": "2.0", "id": request_id, "result": self._request(method, params)}
        except RpcError as exc:
            return {"jsonrpc": "2.0", "id": request_id, "error": exc.as_dict()}
        except Exception as exc:
            return error_reply(request_id, -32603, f"{type(exc).__name__}: {exc}")

    def serve(self, source, sink):
        # One canvas and one brush: requests run strictly in the order they arrive.
        for line in source:
            try:
                reply = self.handle(loads(line))
            except (ValueError, RecursionError) as exc:
                reply = error_reply(None, -32700, str(exc))
            if reply is not None:
                sink.write(frame(reply))
                sink.flush()


def main(argv=None):
    parser = argparse.ArgumentParser(prog="krita-mcp", description=__doc__)
    add_connection_options(parser)
    try:
        config = Config.load(**vars(parser.parse_args(argv)))
        Server(config).serve(sys.stdin.buffer, sys.stdout.buffer)
        return 0
    except (BrokenPipeError, KeyboardInterrupt):
        return 0
    except (ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
