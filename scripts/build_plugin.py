# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 the authors of the krita-agent repository
"""Pack the Krita plugin into dist/krita_mcp_bridge.zip for Krita's plugin importer."""

import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    target = ROOT / "dist" / "krita_mcp_bridge.zip"
    target.parent.mkdir(exist_ok=True)
    source = ROOT / "krita_plugin"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        # Krita's importer finds a plugin only when its folder has an entry of its own.
        archive.mkdir("krita_mcp_bridge")
        for path in sorted(source.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts and path.name != ".DS_Store":
                archive.write(path, path.relative_to(source))
        archive.write(ROOT / "LICENSE", "krita_mcp_bridge/LICENSE")
    print(target)


if __name__ == "__main__":
    main()
