"""The screenshot and its tap markers use one source-pixel camera transform."""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFilter

from .easing import Curve, ease, lerp
from .graphics import Box, Frame, pill
from .spec import Keyframe, Position, Project, Walkthrough
from .timeline import Cue


@dataclass(frozen=True)
class Viewport:
    card: Box
    screen: Box
    radius: int
    step_y: int


def viewport(project: Project, guide: bool) -> Viewport:
    """Fit the native card into the lanes reserved for guide, step and text."""
    phone, caps = project.phone, project.captions
    x, y, width, height = phone.card
    sx, sy, sw, sh = phone.screen
    margin = project.qa.margin
    step_y = max(44, margin) + (188 if guide else 30)
    top = max(y, step_y + (56 if guide else 36))
    bottom = project.video.design_height - margin
    if caps.enabled:
        bottom -= (
            max(0, caps.bottom - margin)
            + round(caps.size * caps.active_scale * 1.32)
            + caps.stroke * 2
            + 12
        )
    available = bottom - top
    k = min(1.0, (1080 - 2 * margin) / width)
    if phone.layout == "fit":
        k = min(k, available / height)
    w, h = round(width * k), min(available, round(height * k))
    if w < 300 or h < 420:
        raise ValueError("Phone would be too small. Adjust the card or caption lane.")
    left = round(x + (width - w) / 2)
    top += (available - h) // 2 if top > y or project.video.design_height > 1350 else 0
    card = (left, top, left + w, top + h)
    screen = (
        left + round((sx - x) * k),
        top + round((sy - y) * k),
        left + w - round((x + width - sx - sw) * k),
        top + h - round((y + height - sy - sh) * k),
    )
    return Viewport(card, screen, round(phone.radius * k), step_y)


@dataclass(frozen=True)
class Camera:
    source: tuple[float, float, float, float]
    scale: float

    def point(self, pos: Position) -> tuple[float, float]:
        return ((pos[0] - self.source[0]) * self.scale, (pos[1] - self.source[1]) * self.scale)


def interpolate(keys: list[Keyframe], time: float, curve: Curve) -> tuple[float, float, float]:
    previous = keys[0]
    for key in keys[1:]:
        if time <= key.at:
            p = ease(curve, (time - previous.at) / (key.at - previous.at))
            x = lerp(previous.center[0], key.center[0], p)
            y = lerp(previous.center[1], key.center[1], p)
            return x, y, max(1, lerp(previous.zoom, key.zoom, p))
        previous = key
    return previous.center[0], previous.center[1], previous.zoom


def camera(
    size: Position, canvas: Position, keys: list[Keyframe], time: float, curve: Curve
) -> Camera:
    width, height = size
    w, h = canvas
    cx, cy, zoom = width / 2, height / 2, 1
    if keys:
        cx, cy, zoom = interpolate(keys, time, curve)
    scale = max(w / width, h / height) * zoom
    if scale > 1.5:
        raise ValueError(
            f"Screenshot enlarged {scale:.2f}×. Use higher resolution or a smaller zoom."
        )
    span_x, span_y = min(width, w / scale), min(height, h / scale)
    x = max(0.0, min(width - span_x, cx - span_x / 2))
    y = max(0.0, min(height - span_y, cy - span_y / 2))
    return Camera((x, y, x + span_x, y + span_y), scale)


@lru_cache(maxsize=16)
def round_mask(size: Position, radius: int) -> Image.Image:
    w, h = size
    mask = Image.new("L", (w * 2, h * 2))
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w * 2 - 1, h * 2 - 1), radius * 2, 255)
    return mask.resize(size, Image.Resampling.LANCZOS)


@lru_cache(maxsize=12)
def shell(size: Position, radius: int) -> tuple[Image.Image, Image.Image]:
    w, h = size
    body = Image.new("RGBA", size, "#0E141B")
    pen = ImageDraw.Draw(body)
    for i, color in enumerate(("#E1E9E9", "#708688", "#273A42", "#162328")):
        pen.rounded_rectangle((i, i, w - 1 - i, h - 1 - i), radius - i, outline=color)
    body.putalpha(round_mask(size, radius))
    shadow = Image.new("L", (w + 96, h + 96))
    shadow.paste(round_mask(size, radius), (48, 48))
    return body, shadow.filter(ImageFilter.GaussianBlur(23)).point(lambda a: int(a * 0.62))


def draw_tap(image: Image.Image, x: float, y: float, r: int, elapsed: float) -> None:
    """A gold locator, approaching fingertip and a decaying press ripple."""
    fade = min(ease("ease_out_cubic", (elapsed + 0.5) / 0.32), max(0, (0.66 - elapsed) / 0.31))
    distance = 1 - ease("ease_out_cubic", (elapsed + 0.4) / 0.4)
    ring = r * (1 + 0.07 * math.sin(elapsed * 10))
    d = ImageDraw.Draw(image, "RGBA")
    for width, color in ((18, (255, 182, 24, 57)), (9, (0, 0, 0, 80)), (6, (255, 201, 60, 255))):
        d.ellipse(
            (x - ring, y - ring, x + ring, y + ring),
            outline=(*color[:3], round(color[3] * fade)),
            width=width,
        )
    if elapsed >= 0:
        p = ease("ease_out_cubic", elapsed / 0.58)
        ripple = r * (1 + 1.22 * p)
        d.ellipse(
            (x - ripple, y - ripple, x + ripple, y + ripple),
            outline=(255, 217, 85, round(245 * (1 - p))),
            width=max(1, round(8 * (1 - p))),
        )
    dot = r * (0.54 - 0.12 * max(0, 1 - abs(elapsed) / 0.13))
    x, y = x + distance * 53, y + distance * 73
    d.ellipse(
        (x - dot, y - dot, x + dot, y + dot),
        (255, 255, 255, round(90 * fade)),
        (255, 255, 255, round(245 * fade)),
        3,
    )


def phone(
    frame: Frame,
    project: Project,
    scene: Walkthrough,
    cue: Cue,
    now: float,
    source: Image.Image,
    shift: float,
    rise: float,
) -> None:
    box = viewport(project, bool(scene.guide and project.avatar))
    label = pill(scene.title, project.theme.accent, scene.step)
    factor = 1.0 if box.step_y > 100 else 0.72
    frame.put("step", label, 540 + shift, box.step_y + rise * 0.34, factor)
    left, top, right, bottom = box.card
    sx, sy, ex, ey = box.screen
    w, h = ex - sx, ey - sy
    offset_x = round(shift)
    offset_y = min(round(rise), project.video.design_height - project.qa.margin - bottom)
    screen_x, screen_y = sx + offset_x, sy + offset_y
    view = camera(source.size, (w, h), scene.camera, now, project.motion.camera)
    shot = source.resize((w, h), Image.Resampling.LANCZOS, box=view.source)
    for i, (tap, at) in enumerate(zip(scene.taps, cue.taps, strict=True)):
        elapsed = now - at
        if -0.5 <= elapsed <= 0.66:
            x, y = view.point(tap.point)
            r = tap.radius
            if abs(elapsed) < 0.1:
                if min(x, y, w - x, h - y) < r:
                    raise ValueError(
                        f"Step {scene.step}: tap {i + 1} leaves visible screen. Reframe the camera."
                    )
                cx, cy = round(x) + screen_x, round(y) + screen_y
                frame.boxes[f"tap_{i}"] = (cx - r, cy - r, cx + r, cy + r)
            draw_tap(shot, x, y, tap.radius, elapsed)

    body, shadow = shell((right - left, bottom - top), box.radius)
    frame.image.paste(
        (0, 0, 0),
        (left + offset_x - 48, top + offset_y - 30, right + offset_x + 48, bottom + offset_y + 66),
        shadow,
    )
    frame.put("card", body, (left + right) / 2 + offset_x, (top + bottom) / 2 + offset_y)
    mask = round_mask((w, h), max(2, box.radius - (sx - left)))
    frame.image.paste(shot, (screen_x, screen_y), mask)
