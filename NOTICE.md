# Notice

This project is free software under the GNU General Public License, version 3 or (at your option) any later version. See [LICENSE](LICENSE). It comes without any warranty.

## Based on krita-mcp

The MCP server in `src/krita_mcp` is a modified version of [krita-mcp](https://github.com/VVittgenstein/krita-mcp) 0.6.0 by VVittgenstein, released under GPL-3.0-or-later.

Changes made in December 2026:

- Removed the tools for hidden Krita processes, projects, several agents, pixel art, recording, video and saving brush presets.
- Renamed the Python package from `krita_agent` to `krita_mcp` and the command from `krita-agent-mcp` to `krita-mcp`.
- Removed the Windows named pipe connection, the command line client and the web interface.
- Connects over TCP on 127.0.0.1 to a Krita plugin instead of a patched Krita.
- Rewrote the tool descriptions, argument schemas and validation for the remaining 26 tools.

The plugin in `krita_plugin` is new code. The event order in `pen.py` follows the stroke input of the krita-mcp patch for Krita.
