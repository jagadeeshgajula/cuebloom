"""Offline regression checks for both shipped layouts and stationary phone shots."""

import math

import numpy as np
import pytest
from PIL import Image

from cuebloom.animation import Animator
from cuebloom.background import Background
from cuebloom.captions import Word, group, tokens
from cuebloom.cli import EXAMPLE
from cuebloom.cutout import prepare_avatar
from cuebloom.qa import intersects
from cuebloom.spec import Celebration, Walkthrough, load
from cuebloom.timeline import Cue, Timeline, resolve


@pytest.mark.parametrize("height", [1350, 1920])
def test_scene_layout_on_both_canvases(tmp_path, height):
    project = load(EXAMPLE / "project.yaml")
    project.video.height = height
    project.avatar.method = "border"
    prepare_avatar(EXAMPLE, project.avatar, tmp_path / "avatar.png")
    lines = []
    for index, scene in enumerate(project.scenes):
        words = [
            Word(text=w, start=i * 0.26, end=i * 0.26 + 0.2)
            for i, w in enumerate(tokens(scene.script))
        ]
        taps = []
        burst = None
        if isinstance(scene, Walkthrough):
            taps = [resolve(tap.at, words, 5) for tap in scene.taps]
        if isinstance(scene, Celebration):
            burst = resolve(scene.at, words, 5)
        lines.append(
            Cue(
                start=index * 5.35,
                duration=5,
                words=words,
                taps=taps,
                burst=burst,
                chunks=group(scene, words, 5, project.captions),
            )
        )
    movie = Timeline(project=project, lines=lines, frames=round(lines[-1].end * 30))
    animator = Animator(movie, EXAMPLE, tmp_path)
    for line in lines:
        for at in [0.6, 3.8, *line.taps]:
            frame = animator.at(math.ceil(30 * (line.start + at)))
            assert frame.image.size == (1080, height)
            assert frame.word is not None
            for name, box in frame.boxes.items():
                x, y, right, bottom = box
                assert min(x, y, 1080 - right, height - bottom) >= 40, (line.start, name, box)
                if name != "caption":
                    assert not intersects(box, frame.boxes["caption"])
            if at in line.taps:
                assert "tap_0" in frame.boxes


def test_background_keeps_motion_behind_a_stationary_card():
    project = load(EXAMPLE / "project.yaml")
    project.theme.particles = 0
    bg = Background(project, EXAMPLE)

    def sample(time):
        frame = bg.draw(time, None)
        frame.paste("white", (220, 288, 860, 1112))
        return np.asarray(frame.convert("L").resize((135, 169), Image.Resampling.BOX), dtype=float)

    assert np.array_equal(sample(31.66), sample(31.66))
    for t in (0, 14.46, 31.66, 34, 43.45):
        assert np.abs(sample(t) - sample(t + 0.75)).mean() > 0.4


def test_camera_rejects_tap_off_screen(tmp_path):
    project = load(EXAMPLE / "project.yaml")
    project.avatar = None
    scene = project.scenes[2]
    project.scenes = [scene]
    scene.taps[0].point = (4, 4)
    cue = Cue(start=0, duration=3, words=[], taps=[1], chunks=[])
    animator = Animator(Timeline(project=project, lines=[cue], frames=90), EXAMPLE, tmp_path)
    with pytest.raises(ValueError, match="Reframe"):
        animator.at(30)
