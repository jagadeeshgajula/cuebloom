"""Make a matte without ever accepting replacement RGB pixels from a model."""

from __future__ import annotations

import logging
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from .spec import Avatar, Rect


def read_image(path: Path) -> Image.Image:
    with Image.open(path) as source:
        return ImageOps.exif_transpose(source).convert("RGBA")


def border_mask(image: Image.Image) -> Image.Image:
    """Key only the flat backdrop reachable from outside the image.

    The flood fill keeps matching colours inside the subject, such as eye
    highlights. The narrow feather is applied exclusively to the matte.
    """
    rgb = np.asarray(image.convert("RGB"), dtype=np.int16)
    edge = np.concatenate((rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]))
    key = np.median(edge, axis=0)
    if np.mean(np.max(abs(edge - key), axis=1) < 28) < 0.8:
        raise ValueError("Uneven background. Use a transparent PNG or install cuebloom[cutout].")
    distance = np.max(abs(rgb - key.astype(np.int16)), axis=2)
    barriers = Image.fromarray(np.where(distance > 62, 255, 0).astype("uint8"))
    padded = ImageOps.expand(barriers, 1, fill=0)
    ImageDraw.floodfill(padded, (0, 0), 128)
    exterior = np.asarray(padded)[1:-1, 1:-1] == 128
    feather = np.clip((distance - 11) * 5, 0, 255)
    mask = np.where(exterior, feather, 255).astype("uint8")
    return Image.fromarray(mask).filter(ImageFilter.GaussianBlur(0.65))


def make_cutout(image: Image.Image, method: str) -> Image.Image:
    image = image.convert("RGBA")
    has_alpha = image.getchannel("A").getextrema()[0] < 255
    if method == "alpha" or (method == "auto" and has_alpha):
        if not has_alpha:
            raise ValueError("Expected transparency in avatar.image for method=alpha")
        return image
    if method in {"auto", "birefnet-general"}:
        try:
            from rembg import new_session, remove

            mask = remove(
                image.convert("RGB"),
                session=new_session("birefnet-general"),
                only_mask=True,
                alpha_matting=False,
            )
        except (ImportError, OSError, RuntimeError, ValueError) as exc:
            if method != "auto":
                raise ValueError(
                    "BiRefNet unavailable. Install cuebloom[cutout] and check the model download."
                ) from exc
            logging.getLogger(__name__).warning(
                "BiRefNet unavailable. Using the solid-border matte."
            )
        else:
            image.putalpha(mask.convert("L"))
            return image
    image.putalpha(border_mask(image))
    return image


def face_metrics(source: Image.Image, matte: Image.Image, face: Rect | None) -> tuple[int, float]:
    """Compare before scaling, in original coordinates, including full RGB."""
    if source.size != matte.size:
        raise ValueError("Cutout dimensions changed")
    if face:
        x, y, w, h = face
        if not (0 <= x < x + w <= source.width and 0 <= y < y + h <= source.height):
            raise ValueError("avatar.face must be inside the source image")
        area = (x, y, x + w, y + h)
        source, matte = source.crop(area), matte.crop(area)
    diff = np.abs(
        np.asarray(source.convert("RGB"), dtype=np.int16) - np.asarray(matte.convert("RGB"))
    )
    coverage = np.mean(np.asarray(matte.getchannel("A")) >= 230)
    return int(diff.max()), float(coverage)


def prepare_avatar(root: Path, avatar: Avatar, output: Path) -> None:
    source = read_image(root / avatar.image)
    matte = make_cutout(source, avatar.method)
    diff, coverage = face_metrics(source, matte, avatar.face)
    if diff or not coverage or (avatar.face and coverage < 0.95):
        raise ValueError(
            "Matte failed to preserve the subject. Check the face rectangle or use alpha."
        )
    matte.save(output)


def trim(image: Image.Image) -> Image.Image:
    bounds = image.getchannel("A").point(lambda a: 255 if a > 8 else 0).getbbox()
    if not bounds:
        raise ValueError("Empty avatar alpha")
    x, y, right, bottom = bounds
    return image.crop(
        (max(0, x - 4), max(0, y - 4), min(right + 4, image.width), min(bottom + 4, image.height))
    )
