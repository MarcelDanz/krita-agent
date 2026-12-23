# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 VVittgenstein (krita-mcp)
# Copyright (C) 2026 the authors of the krita-agent repository
# Modified in the krita-agent repository in December 2026. See NOTICE.md.
"""Address and timeout of the Krita plugin."""

import os
import sys
from dataclasses import dataclass

DEFAULT_PORT = 47113
DEFAULT_TIMEOUT = 90.0


@dataclass(frozen=True)
class Config:
    port: int = DEFAULT_PORT
    timeout: float = DEFAULT_TIMEOUT

    def __post_init__(self):
        if type(self.port) is not int or not 1 <= self.port <= 65535:
            raise ValueError("The port must be between 1 and 65535")
        if type(self.timeout) not in (int, float) or not 0 < self.timeout <= sys.float_info.max:
            raise ValueError("The timeout must be a positive number of seconds")

    @classmethod
    def load(cls, port=None, timeout=None):
        if port is None:
            raw = os.environ.get("KRITA_MCP_PORT", str(DEFAULT_PORT))
            if not raw.isdecimal():
                raise ValueError("KRITA_MCP_PORT must be a port number")
            port = int(raw)
        return cls(port, DEFAULT_TIMEOUT if timeout is None else timeout)


def add_connection_options(parser):
    parser.add_argument("--port", type=int, help=f"port of the Krita plugin (default {DEFAULT_PORT})")
    parser.add_argument("--timeout", type=float, help=f"seconds to wait for Krita (default {DEFAULT_TIMEOUT:g})")
