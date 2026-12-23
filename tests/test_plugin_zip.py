# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 the authors of the krita-agent repository
import subprocess
import sys
import unittest
import zipfile

from .support import ROOT


class PluginZipTests(unittest.TestCase):
    def test_has_the_entries_that_the_krita_importer_looks_for(self):
        built = subprocess.run([sys.executable, ROOT / "scripts/build_plugin.py"], capture_output=True, text=True, check=True)
        with zipfile.ZipFile(built.stdout.strip()) as archive:
            names = archive.namelist()
        for name in ("krita_mcp_bridge.desktop", "krita_mcp_bridge/", "krita_mcp_bridge/__init__.py",
                     "krita_mcp_bridge/LICENSE"):
            self.assertIn(name, names)
