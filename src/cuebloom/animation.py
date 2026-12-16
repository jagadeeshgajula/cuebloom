"""Stateless frame evaluation. Any frame can be drawn directly from timeline.json."""

from __future__ import annotations

import math
from bisect import bisect_right
from pathlib import Path

from PIL import Image, ImageColor, ImageDraw

from .background import Background, star
from .captions import tokens
from .cutout import read_image, trim
from .easing import ease, lerp
from .graphics import (
    DISPLAY,
    HAND,
    INK,
    WHITE,
    Frame,
    caption,
    centered,
    contain,
    font,
    lettering,
    pill,
)
from .phone import phone
from .spec import Celebration, Guide, Headline, Scene, Signature, Walkthrough
from .timeline import Cue, Timeline


def code_art(scene: Headline, cue: Cue, now: float) -> Image.Image:
    code = scene.code or ""
    start = len(tokens(scene.say.split("{code}")[0]))
    visible = len(code)
    if "{code}" in scene.say:
        visible = sum(w.start <= now for w in cue.words[start : start + len(code)])
    size = min(114, 1160 // len(code))
    widths = [font(DISPLAY, size).getlength(char) + size * 0.11 for char in code]
    width = round(sum(widths))
    tile = Image.new("RGBA", (width + 84, size + 96))
    pen = ImageDraw.Draw(tile)
    pen.rounded_rectangle((0, 0, tile.width - 1, tile.height - 1), 42, WHITE)
    cursor = 42
    for j, char in enumerate(code):
        art = lettering(char, size, INK if j < visible else "#ABB9B6")
        x = cursor + widths[j] / 2
        cursor += widths[j]
        centered(tile, art, x, tile.height / 2)
        if j == visible - 1:
            pen.rounded_rectangle(
                (x - size * 0.28, tile.height - 28, x + size * 0.28, tile.height - 17), 6, "#1E8960"
            )
    return contain(tile, 932, tile.height) if tile.width > 932 else tile


def dial(frame: Frame, time: float, duration: float, y: float, accent: str) -> None:
    """A sweep and fine tick marks behind a typographic beat."""
    pen = ImageDraw.Draw(frame.image, "RGBA")
    color = ImageColor.getrgb(accent)
    p = min(1, max(0, time / duration))
    r = 418
    for i in range(60):
        theta = i * math.tau / 60
        dx, dy = math.sin(theta), -math.cos(theta)
        inner = r - (28 if i % 5 == 0 else 13)
        pen.line(
            (540 + r * dx, y + r * dy, 540 + inner * dx, y + inner * dy),
            (*color, 225 if i <= 60 * p else 76),
            width=5,
        )
    bounds = (540 - r - 20, y - r - 20, 540 + r + 20, y + r + 20)
    pen.ellipse(bounds, outline=(*color, 60), width=5)
    pen.arc(bounds, -90, -90 + 360 * p, fill=(*color, 230), width=9)
    x, top = 540 + (r + 16) * math.sin(p * math.tau), y - (r + 16) * math.cos(p * math.tau)
    pen.ellipse((x - 14, top - 14, x + 14, top + 14), accent)
    frame.boxes["dial"] = (86, round(y - 454), 994, round(y + 454))


def sign(frame: Frame, text: str, now: float, y: float, accent: str) -> None:
    art = lettering(text, 148, accent, HAND, weight=650)
    art = contain(art, 740, 145)
    p = ease("ease_in_out_cubic", (now - 0.45) / 1.28)
    w = round(art.width * p)
    if w > 0:
        frame.put("signature", art.crop((0, 0, w, art.height)), 540 - (art.width - w) / 2, y)
    progress = ease("ease_out_cubic", (now - 1.47) / 0.75)
    if round(progress * 170) > 0:
        pen = ImageDraw.Draw(frame.image, "RGBA")
        for i in range(1, round(progress * 170) + 1):
            t = i / 170
            x = 540 + (t - 0.5) * art.width * 0.94
            height = y + art.height / 2 + 19 - 20 * math.sin(2.55 * t)
            r = 1.5 + 3 * math.sin(math.pi * t)
            pen.ellipse((x - r, height - r, x + r, height + r), accent)
        star(pen, x, height, 13 * (1 - progress), ImageColor.getrgb(accent))


class Animator:
    def __init__(self, movie: Timeline, root: Path, data: Path):
        self.movie = movie
        self.root = root
        self.project = project = movie.project
        self.extra = project.video.design_height - 1350
        self.accent = project.theme.accent
        self.background = Background(project, root)
        self.starts = [cue.start for cue in movie.lines]
        self.bursts = [cue.start + cue.burst for cue in movie.lines if cue.burst is not None]
        self.avatar = trim(read_image(data / "avatar.png")) if project.avatar else None
        self.art: dict[str, Image.Image] = {}
        for scene in project.scenes:
            if isinstance(scene, Walkthrough):
                image = read_image(root / scene.image).convert("RGB")
                for pos in [key.center for key in scene.camera] + [tap.point for tap in scene.taps]:
                    if not (0 <= pos[0] < image.width and 0 <= pos[1] < image.height):
                        raise ValueError(
                            f"Step {scene.step}: coordinates {pos} outside {image.size} screenshot"
                        )
                self.art[scene.image] = image
            if isinstance(scene, Headline) and scene.art:
                self.art[scene.art] = trim(read_image(root / scene.art))

    def pose(self, scene: Scene) -> tuple[float, float]:
        """Avatar centre Y and maximum height in design pixels."""
        offset = self.extra * 0.48
        if isinstance(scene, Guide):
            return 431 + offset, 690
        if isinstance(scene, Signature):
            return 384 + offset, 478
        if isinstance(scene, Celebration):
            return 367 + offset, 552
        if isinstance(scene, Headline) and scene.code:
            return 357 + offset, 510
        if isinstance(scene, Walkthrough) and not scene.guide:
            return 115, 0
        return max(self.project.qa.margin, 40) + 74, 136

    def draw_avatar(self, frame: Frame, time: float, index: int) -> None:
        if self.avatar is None:
            return
        scenes, motion = self.project.scenes, self.project.motion
        y, size = self.pose(scenes[index])
        # Begin before a cut and land after it. The avatar is composited once,
        # so a crossfade can never leave a second copy of its face.
        for next_i in (index, index + 1):
            if not 0 < next_i < len(scenes):
                continue
            prev, following = self.movie.lines[next_i - 1 : next_i + 1]
            length = min(motion.guide_seconds, prev.duration, following.duration)
            center = following.start - min(length, following.start - prev.end) / 2
            unit = (time - center) / length + 0.5
            if 0 <= unit <= 1:
                a, b = self.pose(scenes[next_i - 1]), self.pose(scenes[next_i])
                p = ease(motion.guide, unit)
                y, size = lerp(a[0], b[0], p), lerp(a[1], b[1], p)
                break
        if size <= 1:
            return
        if index == 0 and isinstance(scenes[0], Guide):
            size *= 0.82 + 0.18 * ease(scenes[0].curve or motion.enter, time / motion.enter_seconds)
        y += math.sin(time * 2.4) * (2.5 + size / 115)
        art = contain(self.avatar, min(898, size * 1.8), size)
        if size > 280:
            pen = ImageDraw.Draw(frame.image, "RGBA")
            for i in range(6):
                theta = i * math.tau / 6 + 0.25 * math.sin(time * 0.8)
                x = 540 + min(438, art.width * 0.74 + 52) * math.cos(theta)
                top = y + size * 0.42 * math.sin(theta)
                r = (14 + 9 * math.sin(time * 3 + i)) * min(1, (size - 280) / 150)
                star(pen, x, top, r, (*ImageColor.getrgb(self.accent), 185))
        frame.put("avatar", art, 540, y)

    def headline(
        self, frame: Frame, scene: Headline, cue: Cue, now: float, scale: float, shift: float
    ) -> None:
        extra = self.extra * 0.48
        if scene.art:
            art = self.art[scene.art]
            float_y = 10 * math.sin(now * 2.5)
            pic = contain(art, 828, 515)
            frame.put(
                "art", pic, 540 + shift, 474 + extra + float_y, scale * (1 + 0.025 * math.sin(now))
            )
            center = 917 + extra
        elif scene.code:
            frame.title(scene.title, 709 + extra, 91, WHITE, scale=scale)
            frame.put("code", code_art(scene, cue, now), 540 + shift, 919 + extra, scale)
            return
        else:
            center = 651 + extra if scene.eyebrow else 615 + extra
            dial(frame, now, cue.duration, 650 + extra, self.accent)
        labels = scene.title.splitlines()
        if not 1 <= len(labels) <= 2:
            raise ValueError("Headline supports one or two lines")
        if scene.eyebrow:
            frame.put("eyebrow", pill(scene.eyebrow, self.accent), 540, center - 178, scale)
        for i, label in enumerate(labels):
            y = center + 151 * (i - (len(labels) - 1) / 2)
            color = self.accent if i else WHITE
            frame.title(
                label,
                y,
                155 if len(labels) > 1 else 252,
                color,
                width=890 if scene.art else 674,
                scale=scale,
                shift=shift,
                key=f"title{i}",
            )

    def panel(self, frame: Frame, index: int, time: float) -> None:
        scene = self.project.scenes[index]
        cue = self.movie.lines[index]
        now = time - cue.start
        motion = self.project.motion
        clock = time if index == 0 else now + min(0.25, cue.start - self.movie.lines[index - 1].end)
        enter = ease(scene.curve or motion.enter, clock / motion.enter_seconds)
        scale = 0.91 + 0.09 * enter
        rise = 22 * (1 - ease("ease_out_cubic", clock / motion.enter_seconds))
        shift = -54 * (1 - enter) if scene.transition == "slide" else 0
        extra = self.extra * 0.48
        if isinstance(scene, Guide):
            frame.title(scene.title, 900 + extra + rise, 168, WHITE, scale=scale, shift=shift)
            if scene.eyebrow:
                frame.put("eyebrow", pill(scene.eyebrow, self.accent), 540, 1056 + extra, scale)
        elif isinstance(scene, Headline):
            self.headline(frame, scene, cue, now, scale, shift)
        elif isinstance(scene, Walkthrough):
            phone(frame, self.project, scene, cue, now, self.art[scene.image], shift, rise)
        elif isinstance(scene, Celebration):
            elapsed = now - cue.burst
            frame.title(scene.title, 969 + extra, 100, WHITE, scale=scale)
            if elapsed >= 0:
                progress = ease("ease_in_out_cubic", elapsed / scene.count_seconds)
                amount = max(1, round(scene.amount * progress))
                grow = 0.68 + 0.32 * ease("ease_out_back", elapsed / 0.36)
                frame.title(
                    f"+{amount:,}", 790 + extra, 204, self.accent, scale=grow, key="counter"
                )
            else:
                token = Image.new("RGBA", (156, 156))
                pen = ImageDraw.Draw(token)
                pen.ellipse((4, 4, 151, 151), fill="#F6A733", outline="#FFE7A4", width=6)
                pen.ellipse((15, 15, 140, 140), fill="#FFD662", outline="#D88A26", width=5)
                star(pen, 78, 78, 48, (255, 255, 236))
                frame.put("token", token, 540, 784 + extra, scale * (1 + 0.08 * math.sin(now * 7)))
        elif isinstance(scene, Signature):
            frame.title(
                scene.title, 748 + extra if self.avatar else 523 + extra, 128, WHITE, scale=scale
            )
            sign(
                frame,
                scene.signature,
                now,
                957 + extra if self.avatar else 773 + extra,
                self.accent,
            )

    def at(self, number: int) -> Frame:
        """Evaluate a frame, returning both the pixels and the pre-clip content bounds."""
        time = number / self.project.video.fps
        index = max(0, bisect_right(self.starts, time) - 1)
        cue = self.movie.lines[index]
        burst = max((t for t in self.bursts if t <= time), default=None)
        frame = Frame(self.background.draw(time, burst))
        if index + 1 < len(self.starts):
            change = self.starts[index + 1]
            length = min(self.project.motion.transition_seconds, change - cue.end)
            if (
                length > 0
                and time > change - length
                and self.project.scenes[index + 1].transition != "cut"
            ):
                incoming = Frame(frame.image.copy())
                self.panel(incoming, index + 1, time)
                self.panel(frame, index, time)
                p = ease("ease_in_out_cubic", 1 - (change - time) / length)
                frame.image = Image.blend(frame.image, incoming.image, p)
                frame.boxes.update({f"in_{k}": box for k, box in incoming.boxes.items()})
            else:
                self.panel(frame, index, time)
        else:
            self.panel(frame, index, time)
        self.draw_avatar(frame, time, index)
        caption(
            frame,
            self.project.scenes[index],
            cue,
            time - cue.start,
            self.project.captions,
            self.root,
        )
        size = self.project.video.width, self.project.video.height
        if size != frame.image.size:
            frame.image = frame.image.resize(size, Image.Resampling.LANCZOS)
        return frame
