# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 the authors of the krita-agent repository
"""Turn a few pen points into a dense stroke. Plain Python, without Qt or Krita."""

import math

MAX_SAMPLES = 4000


def _spline(a, b, c, d, t):
    """Catmull-Rom interpolation between b and c."""
    return 0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t ** 3)


def dense_stroke(points, step, smooth=True, taper_start=0.0, taper_end=0.0):
    """Return (x, y, pressure, x_tilt, y_tilt) samples that are at most about step pixels apart."""
    knots = []
    for p in points:
        knot = (p["x"], p["y"], p["pressure"], p["x_tilt"], p["y_tilt"])
        if not knots or knot[:2] != knots[-1][:2]:
            knots.append(knot)
    if len(knots) == 1:
        return knots
    total = sum(math.dist(a[:2], b[:2]) for a, b in zip(knots, knots[1:]))
    step = max(step, total / (MAX_SAMPLES - len(knots) - 1))
    samples = [knots[0]]
    for i in range(len(knots) - 1):
        b, c = knots[i], knots[i + 1]
        a = knots[i - 1] if i else b
        d = knots[i + 2] if i + 2 < len(knots) else c
        count = max(1, math.ceil(math.dist(b[:2], c[:2]) / step))
        for k in range(1, count + 1):
            t = k / count
            place = tuple(_spline(a[j], b[j], c[j], d[j], t) if smooth else b[j] + (c[j] - b[j]) * t for j in (0, 1))
            samples.append(place + tuple(b[j] + (c[j] - b[j]) * t for j in (2, 3, 4)))
    if not taper_start and not taper_end:
        return samples
    travelled = [0.0]
    for a, b in zip(samples, samples[1:]):
        travelled.append(travelled[-1] + math.dist(a[:2], b[:2]))
    length = travelled[-1]
    result = []
    for sample, distance in zip(samples, travelled):
        position = distance / length
        factor = 1.0
        if taper_start and position < taper_start:
            factor = position / taper_start
        if taper_end and 1 - position < taper_end:
            factor = min(factor, (1 - position) / taper_end)
        result.append(sample[:2] + (sample[2] * factor,) + sample[3:])
    return result
