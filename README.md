# krita-agent

Lets Claude, or another AI that supports MCP, paint in your normal Krita with Krita's own brushes.

Strokes are sent to the canvas as simulated pen input with pressure and tilt. Bristles, wet paint and blending therefore behave as they do with a real tablet, and each stroke is one undo step. A modified Krita is not needed.

```
Claude  <- MCP ->  krita-mcp  <- 127.0.0.1:47113 ->  Krita plugin  ->  brush
```

## Requirements

- Krita 5.3 (built for and tested with 5.3.4 on macOS, Apple silicon)
- Python 3.12 or newer
- Claude Code

## Setup

### 1. Install the Krita plugin

Build the plugin file in this folder:

```bash
python3 scripts/build_plugin.py
```

Then in Krita:

1. Choose **Tools > Scripts > Import Python Plugin from File…** and select `dist/krita_mcp_bridge.zip`.
2. Confirm that you want to enable the plugin. You can also do this later in **Settings > Configure Krita > Python Plugin Manager** (on macOS: **Krita > Settings…**).
3. Restart Krita.
4. Choose **Tools > Scripts > Krita MCP: status**. It should say "Ready".

### 2. Install the MCP server in your project

Run these commands in the folder of the project where you want to paint:

```bash
python3 -m venv .venv
```

```bash
.venv/bin/pip install git+https://github.com/MarcelDanz/krita-agent.git
```

### 3. Connect Claude Code

Add this to the `.mcp.json` file in the same project folder. Create the file if it does not exist:

```json
{
  "mcpServers": {
    "krita": {
      "command": "${CLAUDE_PROJECT_DIR:-.}/.venv/bin/krita-mcp"
    }
  }
}
```

The server is then available in that project only. Leave Krita open, start a new Claude Code session in the project folder and approve the `krita` server when asked.

### 4. Try it

> Check the connection to Krita. Then create a 1600 × 1200 canvas, preview a few bristle and wet brushes, and paint a small study of a pear.

## Tools

| Area | Tools (each starts with `krita_`) |
|---|---|
| Status | `ping` |
| Documents | `doc_create`, `doc_open`, `doc_save`, `export`, `doc_close`, `doc_info` |
| Looking | `observe_canvas`, `sample_color` |
| Colors and brushes | `set_color`, `list_presets`, `get_brush`, `set_brush`, `brush_preview` |
| Painting | `stroke`, `undo`, `redo` |
| Layers | `layer_list`, `layer_create`, `layer_select`, `layer_update`, `layer_reorder`, `layer_delete`, `layer_import_image`, `layer_duplicate`, `layer_merge_down` |

## Good to know

- **Keep Krita open with its canvas visible.** Hidden operation is not possible on macOS.
- **Do not use the mouse in Krita during a stroke.** Your pointer is not moved.
- Close dialogs in Krita. The plugin refuses to work while one is open.
- Strokes outside the visible part of the canvas make Krita zoom out to the whole canvas first.
- Undo does not cover layer opacity, visibility, locks and names. Moving a layer takes several undo steps.
- Reading single layers and importing images need an 8-bit RGBA document. Documents from `doc_create` are.

## Problems

| Problem | Solution |
|---|---|
| "Krita is not reachable" | Open Krita and check **Tools > Scripts > Krita MCP: status**. |
| Status says the port is not available | Close a second Krita. To use another port, add `port=47200` under `[krita_mcp_bridge]` in Krita's `kritarc`, and add `"env": {"KRITA_MCP_PORT": "47200"}` to the `krita` entry in `.mcp.json`. |
| "Krita did not show a canvas" | Bring the Krita window to the front. |
| Strokes return `painted: false` | Check for a selection, a locked layer, low pressure or an eraser brush. |

## Security

The plugin accepts connections only from this computer and has no password. Any program running on your Mac could send it commands, including opening and saving files. Web pages cannot. Turn it off with **Tools > Scripts > Krita MCP: accept connections**, or disable the plugin.

## Development

```bash
PYTHONPATH=src python3 -m unittest
```

`tests/test_in_krita.py` runs every tool in a hidden Krita with a temporary profile. Krita cannot open its window there, so the canvas window and the brush are replaced. Painting itself has to be tried in a visible Krita. Set `KRITARUNNER` if Krita is not in `/Applications`.

## License

GPL-3.0-or-later, see [LICENSE](LICENSE). The MCP server is based on [krita-mcp](https://github.com/VVittgenstein/krita-mcp) by VVittgenstein, which uses the same license. [NOTICE.md](NOTICE.md) lists the changes.
