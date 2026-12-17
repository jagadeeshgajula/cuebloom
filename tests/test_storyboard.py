import json
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from cuebloom.cli import EXAMPLE
from cuebloom.easing import CURVES, ease, ease_in_out_cubic, ease_out_back, ease_out_cubic
from cuebloom.phone import camera, viewport
from cuebloom.qa import project_matches
from cuebloom.spec import Keyframe, Project, Voice, load
from cuebloom.timeline import Timeline


def test_bundled_example_and_defaults():
    project = load(EXAMPLE / "project.yaml")
    assert len(project.scenes) == 11
    assert {s.kind for s in project.scenes} == {
        "phone",
        "guide",
        "headline",
        "celebrate",
        "signature",
    }
    assert project.voice == Voice()
    assert project.voice.provider == "kokoro" and project.voice.name == "af_heart"
    assert (project.voice.rate, project.voice.pitch, project.voice.volume) == ("+8%", "+0Hz", "+0%")
    assert project.captions.max_words == 2
    assert project.music.duck.threshold == 0.02
    assert (project.music.tokens, project.music.crossfade) == (300, 2)
    assert (project.video.crf, project.video.preset) == (17, "medium")
    assert all((EXAMPLE / s.image).is_file() for s in project.scenes if s.kind == "phone")


def test_matching_provider_and_voice_defaults():
    assert Voice(provider="edge").name == "en-US-AvaNeural"
    assert Voice(name="en-US-AriaNeural").provider == "edge"
    full = "Microsoft Server Speech Text to Speech Voice (en-US, AvaNeural)"
    assert Voice(name=full) == Voice(provider="edge", name=full)
    with pytest.raises(ValidationError, match="Kokoro voice"):
        Voice(provider="kokoro", name=full)
    assert Voice(name="am_michael").provider == "kokoro"
    assert Voice.model_validate_json(Voice().model_dump_json()) == Voice()


def test_saved_musicgen_timeline_preserves_original_source_for_qa(tmp_path):
    project = load(EXAMPLE / "project.yaml")
    saved = project.model_dump()
    saved["music"]["source"] = "musicgen"
    path = tmp_path / "timeline.json"
    path.write_text(json.dumps({"project": saved, "lines": [], "frames": 30}))
    historical = Timeline.read(path)
    assert historical.project.music.source == "musicgen"
    assert not project_matches(project, historical.project)
    with pytest.warns(UserWarning, match="MusicGen has been retired"):
        assert Project.model_validate(saved) == project


def test_qa_ignores_unused_audio_defaults_but_checks_active_settings():
    project = Project(
        name="legacy",
        voice={"provider": "recorded"},
        scenes=[{"kind": "headline", "title": "Hi", "say": "Hello", "take": "line.wav"}],
    )
    saved = project.model_copy(deep=True)
    saved.music.prompt = "Previous MusicGen default"
    saved.voice.name = "en-US-AvaNeural"
    assert project_matches(project, saved)
    saved.music.bpm += 1
    assert not project_matches(project, saved)
    saved.music.bpm = project.music.bpm
    project.music.source = saved.music.source = "acestep"
    assert not project_matches(project, saved)
    saved.music.prompt = project.music.prompt
    project.voice = Voice()
    saved.voice = Voice(name="af_bella")
    assert not project_matches(project, saved)


@pytest.mark.parametrize(
    "bad",
    [
        {"video": {"width": 1079}},
        {"video": {"height": 1080}},
        {"voice": {"rate": "fast"}},
        {"voice": {"rate": "-100%"}},
        {"voice": {"name": "af_haert"}},
        {"voice": {"provider": "kokoro", "name": "en-US-AvaNeural"}},
        {"voice": {"provider": "edge", "name": "af_heart"}},
        {"voice": {"pitch": "+5Hz"}},
        {"voice": {"provider": "recorded"}},
        {"music": {"source": "file"}},
        {"scenes": []},
        {"scenes": [{"kind": "guide", "title": "Hi", "say": "Hello"}]},
        {"scenes": [{"kind": "headline", "title": "Hi", "say": "{code}!"}]},
        {
            "scenes": [
                {
                    "kind": "phone",
                    "image": "phone.png",
                    "step": 1,
                    "say": "Go!",
                    "title": "Tap",
                    "camera": [{"at": 2, "center": [100, 100]}, {"at": 1, "center": [100, 200]}],
                }
            ]
        },
        {"theme": {"accent": "red"}},
        {"captions": {"typo": True}},
        {"motion": {"camera": "unknown"}},
        {"qa": {"lufs": float("nan")}},
    ],
)
def test_reject_invalid_storyboards(tmp_path: Path, bad):
    data = {"name": "test", "scenes": [{"kind": "headline", "say": "Hello!", "title": "Hi"}], **bad}
    path = tmp_path / "test.yaml"
    path.write_text(yaml.safe_dump(data))
    with pytest.raises(ValidationError):
        load(path)


@pytest.mark.parametrize("name", CURVES)
def test_easing_endpoints(name):
    assert ease(name, -0.1) == ease(name, 0) == 0
    assert ease(name, 1.1) == ease(name, 1) == 1


def test_motion_shapes():
    assert ease_in_out_cubic(0.5) == 0.5
    assert ease_in_out_cubic(0.2) == pytest.approx(1 - ease_in_out_cubic(0.8))
    assert ease_out_cubic(0.5) > 0.5
    assert ease_out_back(0.75) > 1


def test_camera_and_tap_share_pixel_transform():
    keys = [Keyframe(at=0, center=(500, 1000)), Keyframe(at=2, center=(700, 1200), zoom=2)]
    view = camera((1000, 2000), (500, 800), keys, 1, "ease_in_out_cubic")
    assert view.scale == 0.75
    assert view.point((600, 1100)) == pytest.approx((250, 400))
    view = camera((1000, 2000), (500, 800), [], 0, "linear")
    assert view.source == (0, 200, 1000, 1800)
    with pytest.raises(ValueError, match="resolution"):
        camera((100, 200), (500, 800), [], 0, "linear")


def test_native_and_caption_safe_phone():
    p = Project(name="p", scenes=[dict(kind="headline", title="One", say="One.")])
    p.captions.enabled = False
    layout = viewport(p, False)
    assert layout.card == (220, 110, 860, 1290)
    assert layout.screen == (232, 118, 848, 1282)
    assert layout.radius == 54
    p.captions.enabled = True
    layout = viewport(p, True)
    assert layout.card[3] < 1140
    assert layout.card[1] > layout.step_y + 38
