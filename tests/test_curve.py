# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 the authors of the krita-agent repository
import importlib.util
import math
import unittest

from .support import ROOT

spec = importlib.util.spec_from_file_location("curve", ROOT / "krita_plugin/krita_mcp_bridge/curve.py")
curve = importlib.util.module_from_spec(spec)
spec.loader.exec_module(curve)


def point(x, y, pressure=1.0):
    return {"x": x, "y": y, "pressure": pressure, "x_tilt": 0, "y_tilt": 0}


class CurveTests(unittest.TestCase):
    def test_passes_through_the_points_without_gaps(self):
        points = [point(0, 0, 0.2), point(100, 80), point(200, 0, 0.4)]
        samples = curve.dense_stroke(points, 4)
        for p in points:
            self.assertTrue(any(math.dist((p["x"], p["y"]), s[:2]) < 1e-9 for s in samples))
        self.assertLess(max(math.dist(a[:2], b[:2]) for a, b in zip(samples, samples[1:])), 8)
        self.assertTrue(all(0.2 <= s[2] <= 1 for s in samples))

    def test_straight_lines(self):
        samples = curve.dense_stroke([point(0, 0), point(10, 0), point(10, 10)], 1, smooth=False)
        self.assertTrue(all(s[1] == 0 or s[0] == 10 for s in samples))

    def test_taper(self):
        samples = curve.dense_stroke([point(0, 0), point(100, 0)], 1, taper_start=0.2, taper_end=0.2)
        self.assertEqual((samples[0][2], samples[50][2], samples[-1][2]), (0, 1, 0))

    def test_dot_and_very_long_stroke(self):
        self.assertEqual(len(curve.dense_stroke([point(5, 5), point(5, 5)], 1)), 1)
        self.assertLessEqual(len(curve.dense_stroke([point(0, 0), point(90000, 0)], 1)), curve.MAX_SAMPLES)
