"""Named motion curves. Time is clamped but a spring may overshoot."""

from math import pi, sin
from typing import Literal

Curve = Literal[
    "linear", "ease_out_cubic", "ease_in_out_cubic", "ease_out_back", "ease_out_elastic"
]


def ease_out_cubic(t: float) -> float:
    return 1 - (1 - t) ** 3


def ease_in_out_cubic(t: float) -> float:
    return 4 * t**3 if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2


def ease_out_back(t: float, s: float = 1.4) -> float:
    return 1 + (s + 1) * (t - 1) ** 3 + s * (t - 1) ** 2


def ease_out_elastic(t: float) -> float:
    if t in (0, 1):
        return t
    return 2 ** (-10 * t) * sin((10 * t - 0.75) * (2 * pi / 3)) + 1


CURVES = {
    "linear": float,
    "ease_out_cubic": ease_out_cubic,
    "ease_in_out_cubic": ease_in_out_cubic,
    "ease_out_back": ease_out_back,
    "ease_out_elastic": ease_out_elastic,
}


def ease(name: Curve, t: float) -> float:
    if t <= 0 or t >= 1:
        return 0.0 if t <= 0 else 1.0
    return CURVES[name](t)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t
