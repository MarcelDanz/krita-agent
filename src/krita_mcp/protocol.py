# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 VVittgenstein (krita-mcp)
# Copyright (C) 2026 the authors of the krita-agent repository
# Modified in the krita-agent repository in December 2026. See NOTICE.md.
"""JSON framing and error reporting for the Krita connection and MCP."""

import json
import math


class ProtocolError(Exception):
    """The peer's message does not satisfy the protocol."""


class RpcError(Exception):
    def __init__(self, code: int, message: str, data=None):
        super().__init__(message)
        self.code = code
        self.data = data

    def as_dict(self):
        result = {"code": self.code, "message": str(self)}
        if self.data is not None:
            result["data"] = self.data
        return result


def _invalid_constant(token):
    raise ValueError(f"Invalid JSON number {token}")


def _finite_float(token):
    value = float(token)
    if not math.isfinite(value):
        raise ValueError(f"JSON number is outside the finite floating-point range: {token}")
    return value


def loads(data: bytes | str):
    if isinstance(data, bytes):
        data = data.decode("utf-8")
    return json.loads(data, parse_constant=_invalid_constant, parse_float=_finite_float)


def frame(message) -> bytes:
    text = json.dumps(message, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return (text + "\n").encode("utf-8", errors="backslashreplace")


def diagnostic(exc):
    if isinstance(exc, RpcError):
        return exc.as_dict()
    return {"type": type(exc).__name__, "message": str(exc)}
