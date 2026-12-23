# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 the authors of the krita-agent repository
"""Errors that are reported to the MCP client."""


class AgentError(Exception):
    """A request that cannot be carried out. The message is meant for the AI."""

    def __init__(self, message, code=-32003):
        super().__init__(message)
        self.code = code


def require(condition, message, code=-32003):
    if not condition:
        raise AgentError(message, code)
