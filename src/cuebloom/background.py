"""Seeded atmospheric layers. All decorative particles sit behind the content."""

import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageColor, ImageDraw, ImageOps

from .cutout import read_image
from .spec import Project


def star(pen: ImageDraw.ImageDraw, x: float, y: float, r: float, color: tuple) -> None:
    pen.polygon(
        [
            (x, y - r),
            (x + r * 0.19, y - r * 0.2),
            (x + r * 0.85, y),
            (x + r * 0.19, y + r * 0.2),
            (x, y + r),
            (x - r * 0.19, y + r * 0.2),
            (x - r * 0.85, y),
            (x - r * 0.19, y - r * 0.2),
        ],
        fill=color,
    )


class Background:
    def __init__(self, project: Project, root: Path):
        theme = project.theme
        self.height = project.video.design_height
        size = (1080, self.height)
        if theme.backdrop:
            self.plate = ImageOps.fit(read_image(root / theme.backdrop).convert("RGB"), size)
        else:
            self.plate = Image.new("RGB", size, theme.background)
        # Keep light moving on both sides of a stationary phone. Rendering a
        # precomputed soft mask avoids re-blurring a full frame on every tick.
        self.orbs = []
        y, x = np.mgrid[-1:1:256j, -1:1:256j]
        light = np.clip(1 - (x**2 + y**2), 0, 1) ** 3
        for i, color in enumerate(theme.orbs):
            opacity = (38, 22, 46)[i] if theme.backdrop else (68, 33, 86)[i]
            mask = Image.fromarray(np.round(opacity * light).astype("uint8")).resize((1120, 1120))
            self.orbs.append((ImageColor.getrgb(color), mask))
        y, x = np.mgrid[0:1:256j, 0:1:200j]
        mask = np.clip(0.52 * ((x - 0.5) ** 2 + (y - 0.43) ** 2) + 0.4 * y**4, 0, 1)
        self.plate.paste(
            (1, 8, 20), (0, 0, *size), Image.fromarray((mask * 255).astype("uint8")).resize(size)
        )
        rng = np.random.default_rng(project.seed)
        self.motes = rng.random((theme.particles, 5)).tolist()
        self.palette = [
            ImageColor.getrgb(c)
            for c in (theme.accent, "#FFC93C", "#FFFFFE", "#6AECBE", "#ECA7FF", "#68AFFC")
        ]
        self.confetti = rng.random((theme.confetti, 6)).tolist()

    def draw(self, time: float, burst: float | None) -> Image.Image:
        image = self.plate.copy()
        for i, (color, mask) in enumerate(self.orbs):
            phase = time * 0.72 + i * 2.1
            left = round((0.12, 0.5, 0.89)[i] * 1080 + 159 * math.sin(phase)) - 560
            top = round((0.27, 0.38, 0.69)[i] * self.height + 194 * math.cos(phase)) - 560
            image.paste(color, (left, top, left + mask.width, top + mask.height), mask)
        pen = ImageDraw.Draw(image, "RGBA")
        for i, (a, b, speed, phase, radius) in enumerate(self.motes):
            x = 1080 * a + 22 * math.sin(0.8 * time + 22 * b)
            y = (b * self.height - time * (16 + speed * 46)) % self.height
            amp = 0.5 + 0.5 * math.sin(phase * 6 + time * (1.2 + speed * 2))
            r = 1.3 + radius * (1 + amp) * 1.6
            color = self.palette[i % 3] + (round(50 + 155 * amp),)
            if i % 7 == 0:
                star(pen, x, y, r * 3, color)
            else:
                pen.ellipse((x - r, y - r, x + r, y + r), color)
        if burst is not None and 0 <= time - burst < 3.25:
            self.celebrate(pen, time - burst)
        return image

    def celebrate(self, pen: ImageDraw.ImageDraw, elapsed: float) -> None:
        for i, (delay, angle, speed, spin, size, jitter) in enumerate(self.confetti):
            t = elapsed - delay * 0.25
            if t < 0 or t > 3:
                continue
            side = (-1) ** i
            strength = (1400 + speed * 1280) * self.height / 1350
            theta = 0.15 + 0.6 * angle
            travel = strength * (1 - math.exp(-1.4 * t)) / 1.4
            x = 540 + side * (travel * math.sin(theta) * 0.58 - 480 + jitter * 60)
            y = self.height + 12 - travel * math.cos(theta) + 262 * t**2
            rot = (spin - 0.5) * 20 * t
            a, b = 7 + size * 6, 5 * math.cos(11 * t + jitter)
            ux, uy = math.cos(rot), math.sin(rot)
            points = [
                (x + w * ux - h * uy, y + w * uy + h * ux)
                for w, h in ((a, b), (-a, b), (-a, -b), (a, -b))
            ]
            pen.polygon(points, self.palette[i % 6] + (int(250 * min(1, (3 - t) / 0.7)),))
