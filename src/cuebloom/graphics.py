"""Pillow primitives. Content boxes refer to the exact pixels pasted into each frame."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageColor, ImageDraw, ImageFont

from .captions import active, punctuate
from .easing import ease_out_back
from .spec import Captions, Scene
from .timeline import Cue

FONTS = Path(__file__).parent / "fonts"
DISPLAY = FONTS / "DMSans.ttf"
BOLD = FONTS / "DejaVuSans-Bold.ttf"
HAND = FONTS / "Caveat.ttf"
WHITE = "#FCFFF9"
INK = "#0B1421"
Box = tuple[int, int, int, int]


@lru_cache(maxsize=80)
def font(path: Path, size: int, weight: int = 850) -> ImageFont.FreeTypeFont:
    face = ImageFont.truetype(str(path), size)
    if path == DISPLAY:
        face.set_variation_by_axes([36, weight])
    elif path == HAND:
        face.set_variation_by_axes([min(700, weight)])
    return face


@lru_cache(maxsize=256)
def lettering(
    text: str, size: int, color: str, path: Path = DISPLAY, stroke: int = 0, weight: int = 850
) -> Image.Image:
    ft = font(path, size, weight)
    left, top, right, bottom = ft.getbbox(text, stroke_width=stroke)
    art = Image.new("RGBA", (max(1, right - left + 6), max(1, bottom - top + 6)))
    ImageDraw.Draw(art).text(
        (3 - left, 3 - top), text, font=ft, fill=color, stroke_width=stroke, stroke_fill="black"
    )
    bounds = art.getbbox()
    if not bounds:
        raise ValueError("A text label has no visible glyphs")
    return art.crop(bounds)


def contain(art: Image.Image, width: float, height: float) -> Image.Image:
    ratio = min(width / art.width, height / art.height)
    size = (max(1, round(art.width * ratio)), max(1, round(art.height * ratio)))
    if size == art.size:
        return art
    return art.resize(size, Image.Resampling.LANCZOS)


def centered(image: Image.Image, art: Image.Image, x: float, y: float) -> None:
    image.alpha_composite(art, (round(x - art.width / 2), round(y - art.height / 2)))


@lru_cache(maxsize=64)
def pill(label: str, accent: str, number: int | None = None) -> Image.Image:
    small = number is None
    h = 62 if small else 76
    text = lettering(label, 31 if small else 41, accent if small else WHITE, weight=800)
    if text.width > 780:
        text = contain(text, 780, 46)
        if text.height < 21:
            raise ValueError("Shorten the step title or eyebrow to keep it legible")
    w = text.width + (74 if small else 119)
    art = Image.new("RGBA", (w, h))
    pen = ImageDraw.Draw(art)
    pen.rounded_rectangle(
        (0, 0, w - 1, h - 1), h // 2, (8, 23, 31, 192), ImageColor.getrgb(accent) + (130,), 2
    )
    if not small:
        pen.ellipse((9, 9, 66, 66), accent)
        centered(art, lettering(str(number), 32, INK, weight=900), 38, 38)
    centered(art, text, w / 2 + (0 if small else 25), h / 2)
    return art


class Frame:
    def __init__(self, image: Image.Image):
        self.image = image
        self.boxes: dict[str, Box] = {}
        self.word: int | None = None

    def put(
        self,
        key: str,
        art: Image.Image,
        x: float,
        y: float,
        scale: float = 1.0,
    ) -> None:
        if scale <= 0:
            return
        if scale != 1:
            art = contain(art, art.width * scale, art.height * scale)
        left, top = round(x - art.width / 2), round(y - art.height / 2)
        mask = art.getchannel("A")
        self.image.paste(art, (left, top), mask)
        self.boxes[key] = (left, top, left + art.width, top + art.height)

    def title(
        self,
        text: str,
        y: float,
        size: int,
        color: str,
        *,
        width: int = 920,
        scale: float = 1.0,
        shift: float = 0,
        key: str = "title",
    ) -> None:
        art = lettering(text, size, color)
        ratio = min(1, width / art.width)
        if ratio * size < 32:
            raise ValueError(f"Label too long to remain legible: {text!r}")
        self.put(key, art, 540 + shift, y, scale * ratio)


@lru_cache(maxsize=96)
def caption_art(
    words: tuple[str, ...],
    index: int,
    path: Path,
    size: int,
    stroke: int,
    scale: float,
    normal: str,
    highlight: str,
) -> Image.Image:
    # Fixed slots and a common baseline avoid horizontal jitter on word changes.
    big = font(path, round(size * scale))
    slots = [big.getlength(word) + 2 * stroke for word in words]
    space = max(10, round(size * 0.16))
    width = round(sum(slots)) + (len(slots) - 1) * space + 2 * stroke + 8
    height = round(2 * size) + 4 * stroke
    art = Image.new("RGBA", (width, height))
    d = ImageDraw.Draw(art)
    cursor = stroke + 4
    for i, (word, slot) in enumerate(zip(words, slots, strict=True)):
        ft = big if i == index else font(path, size)
        x = cursor + slot / 2
        y = round(height * 0.65)
        d.text(
            (x, y + 5),
            word,
            anchor="ms",
            font=ft,
            fill=(0, 0, 0, 148),
            stroke_width=stroke,
            stroke_fill=(0, 0, 0, 148),
        )
        d.text(
            (x, y),
            word,
            anchor="ms",
            font=ft,
            fill=highlight if i == index else normal,
            stroke_width=stroke,
            stroke_fill="black",
        )
        cursor += slot + space
    ink = art.crop(art.getbbox())
    if ink.width > 940:
        if 940 / ink.width * size < 36:
            raise ValueError("Caption too wide. Shorten the word or lower captions.max_words.")
        return contain(ink, 940, height)
    return ink


def caption(frame: Frame, scene: Scene, cue: Cue, now: float, style: Captions, root: Path) -> None:
    # A frame exactly at a boundary must belong to the new word even when
    # subtraction of two absolute timestamps rounded a few ULPs down.
    current = active(cue.chunks, cue.words, now + 1e-10)
    if not current:
        return
    chunk, index = current
    frame.word = index
    text = tuple(punctuate(scene.script, cue.words)[chunk.first : chunk.stop])
    path = root / style.font if style.font else BOLD
    ink = caption_art(
        text,
        index - chunk.first,
        path,
        style.size,
        style.stroke,
        style.active_scale,
        style.color,
        style.active,
    )
    pop = min(1, (now - chunk.start) / 0.125)
    scale = 0.94 + 0.06 * ease_out_back(pop)
    y = frame.image.height - style.bottom - ink.height * scale / 2
    frame.put("caption", ink, 540, y, scale)
