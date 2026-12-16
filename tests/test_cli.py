import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from cuebloom.media import ffmpeg, write_wav
from cuebloom.music import clock
from cuebloom.spec import load


def cli(*args, status=0):
    result = subprocess.run(
        [sys.executable, "-m", "cuebloom", *map(str, args)], capture_output=True, text=True
    )
    assert result.returncode == status, result.stdout + result.stderr
    return result.stdout + result.stderr


@pytest.mark.parametrize(
    "cmd", ["init", "render", "doctor", "qa", "voices", "audition", "cutout", "skill"]
)
def test_subcommand_help(cmd):
    assert "usage:" in cli(cmd, "--help")


def test_cli_setup(tmp_path):
    assert "Required media tools" in cli("doctor")
    assert "en-US-AvaNeural" in cli("voices")
    assert cli("skill") == (Path(__file__).parents[1] / "SKILL.md").read_text(encoding="utf-8")
    root = tmp_path / "sample"
    cli("init", root, "--template", "shorts")
    assert load(root / "project.yaml").video.height == 1920
    assert (root / "seed.png").exists()
    assert "already exists" in cli("init", root, status=2)
    cli("cutout", root / "sprig.png", "--method", "border", "-o", tmp_path / "cut.png")
    with Image.open(tmp_path / "cut.png") as image:
        assert image.mode == "RGBA"


def test_black_freeze_and_no_audio_fail_qa(tmp_path):
    movie = tmp_path / "corrupt.mp4"
    ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "color=black:s=432x540:r=15:d=2",
        "-pix_fmt",
        "yuv420p",
        "-c:v",
        "libx264",
        movie,
    )
    report = cli("qa", movie, "--media-only", status=1)
    for expected in ["Black frames", "Frozen frames", "Audio", "Resolution and rate"]:
        assert f"FAIL  {expected}" in report
    assert movie.with_suffix(".sheet.jpg").exists()
    assert not json.loads(movie.with_suffix(".qa.json").read_text())["passed"]


def recorded_project(folder: Path):
    t = clock(2.4)
    take = (0.14 + 0.05 * np.cos(t * 12)) * np.sin(2 * np.pi * (260 * t + 2 * t**2))
    write_wav(folder / "line.wav", take)
    words = [dict(text="Test", start=0.1, end=0.45), dict(text="time", start=0.5, end=0.85)]
    (folder / "line.json").write_text(json.dumps(words))
    spec = dict(
        name="demo",
        video=dict(width=432, height=540, fps=15, preset="ultrafast"),
        voice=dict(provider="recorded", tail=0.4),
        scenes=[dict(kind="headline", title="Test", say="Test time!", take="line.wav")],
    )
    (folder / "project.json").write_text(json.dumps(spec))
    return folder / "project.json"


def test_offline_end_to_end_and_stale_evidence(tmp_path):
    project = recorded_project(tmp_path)
    movie = tmp_path / "build" / "demo.mp4"
    data = movie.with_suffix(".cuebloom")
    cli("render", project, "--frames")
    assert movie.stat().st_size > 10_000
    timeline = json.loads((data / "timeline.json").read_text())
    assert len(list((data / "frames").glob("*.png"))) == timeline["frames"]
    assert timeline["lines"][0]["chunks"][-1]["end"] == 2.4
    assert "PENDING" in cli("qa", movie, "--spec", project)
    assert "FAIL  Listening" in cli("qa", movie, "--release", status=1)
    # The signal here is a test tone, so exercise supplied review inputs only
    # in the unit test. No subjective rating is manufactured for this clip.
    before = movie.read_bytes()
    (tmp_path / "line.json").write_text("[]")
    assert "boundaries differ" in cli("render", project, status=2)
    assert movie.read_bytes() == before
    with (data / "layout.jsonl").open("a") as file:
        file.write("{}\n")
    assert "FAIL  Render provenance" in cli("qa", movie, status=1)
