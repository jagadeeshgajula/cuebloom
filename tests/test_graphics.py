import json

import numpy as np
import pytest
from PIL import Image, ImageDraw

from cuebloom.captions import Word, group
from cuebloom.cutout import face_metrics, make_cutout
from cuebloom.qa import Report, intersects, layout_checks, review_checks
from cuebloom.spec import Project
from cuebloom.timeline import Cue, Timeline


def test_border_removal_preserves_face_and_internal_whites():
    im = Image.new("RGB", (200, 200), "white")
    pen = ImageDraw.Draw(im)
    pen.ellipse((15, 15, 185, 185), "#FF7755")
    pen.ellipse((77, 77, 97, 97), "white")
    out = make_cutout(im, "border")
    assert out.getpixel((0, 0))[3] == 0
    assert out.getpixel((88, 88))[3] == 255
    assert np.array_equal(np.array(out)[:, :, :3], np.array(im))
    assert face_metrics(im, out, (70, 70, 60, 60)) == (0, 1)
    out.putpixel((79, 79), (1, 2, 3, 255))
    assert face_metrics(im, out, (70, 70, 60, 60))[0] > 2
    assert make_cutout(out, "auto").tobytes() == out.tobytes()
    with pytest.raises(ValueError, match="transparency"):
        make_cutout(im, "alpha")


def test_bounds_and_caption_collision(tmp_path):
    assert not intersects((0, 0, 100, 100), (100, 0, 150, 150))
    p = Project(name="test", scenes=[dict(kind="headline", title="Hi", say="Go")])
    words = [Word(text="Go", start=0, end=0.1)]
    cue = Cue(
        start=0,
        duration=0.2,
        words=words,
        taps=[],
        chunks=group(p.scenes[0], words, 0.2, p.captions),
    )
    movie = Timeline(project=p, lines=[cue], frames=2)
    bad = [
        dict(frame=0, boxes={"avatar": [360, 12, 720, 600], "caption": [470, 500, 650, 575]}),
        dict(frame=1, boxes={"avatar": [360, 40, 720, 600]}),
    ]
    (tmp_path / "layout.jsonl").write_text("".join(json.dumps(v) + "\n" for v in bad))
    report = Report()
    layout_checks(report, tmp_path, movie)
    assert {c.name for c in report.checks if c.status == "FAIL"} == {
        "Safe margins",
        "Caption bounds",
        "Caption continuity",
    }


def test_release_requires_review_and_matching_transcript(tmp_path):
    p = Project(
        name="test",
        scenes=[dict(kind="headline", title="Gift", say="Use {code}!", code="EXAMPLE123")],
    )
    report = Report()
    review_checks(report, p, None, None, True)
    assert not report.passed
    text = tmp_path / "transcript.txt"
    text.write_text("use example123")
    report = Report()
    review_checks(report, p, text, 7, True)
    assert report.passed
    text.write_text("Use another")
    report = Report()
    review_checks(report, p, text, 6, True)
    assert all(c.status == "FAIL" for c in report.checks)
