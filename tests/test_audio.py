import json
from pathlib import Path

import numpy as np
import pytest

from cuebloom import acestep
from cuebloom.audio import master, target, voice_margin
from cuebloom.media import RATE, decode, measure, write_wav
from cuebloom.music import clock, db_gain, loop, soundtrack
from cuebloom.spec import Music, Quality, Voice
from cuebloom.speech import process_line


def test_equal_power_loop():
    clip = np.array([[1, 0]] * 6 + [[0, 1]] * 6, dtype=np.float32)
    out = loop(clip, 30, 4 / RATE)
    assert out.shape == (30, 2)
    assert np.sum(out**2, axis=1) == pytest.approx(np.ones(30))
    assert 0 < out[9, 1] < 1
    assert np.array_equal(loop(clip, 4, 2), clip[:4])


def test_usable_voice_margin_only_in_speech():
    voice = np.r_[np.zeros(RATE), np.full(RATE, 0.2)]
    music = np.full((2 * RATE, 2), 0.5)
    music[RATE:] = 0.02
    assert voice_margin(voice, music) == pytest.approx(20)
    assert db_gain(-20) == pytest.approx(0.1)
    with pytest.raises(ValueError, match="active narration"):
        voice_margin(voice[:RATE], music[:RATE])


def test_seeded_procedural_music_and_off(tmp_path):
    a = soundtrack(Music(), 3 * RATE, tmp_path, 11)
    assert a.shape == (3 * RATE, 2)
    assert np.array_equal(a, soundtrack(Music(), 3 * RATE, tmp_path, 11))
    assert not np.allclose(a[:, 0], a[:, 1])
    assert not soundtrack(Music(source="off"), RATE, tmp_path, 11).any()


def test_legacy_musicgen_uses_free_score_without_models(tmp_path):
    with pytest.warns(UserWarning, match="MusicGen has been retired"):
        legacy = Music(source="musicgen", tokens=750, top_k=12)
    assert legacy.source == "procedural"
    assert np.array_equal(
        soundtrack(legacy, RATE, tmp_path, 11), soundtrack(Music(), RATE, tmp_path, 11)
    )


def test_acestep_request_stereo_mix_and_cache(tmp_path, monkeypatch):
    requests = []

    def synthesize(command):
        assert command[:4] == ["ace-synth", "--models", str(tmp_path), "--request"]
        path = Path(command[4])
        requests.append(json.loads(path.read_text()))
        t = clock(1)
        music = np.stack([np.sin(600 * t), np.cos(800 * t)], axis=1)
        padded = np.pad(music, ((RATE, 2 * RATE), (0, 0)), constant_values=0.0001)
        write_wav(path.with_name("bed0.wav"), padded)

    monkeypatch.setattr(acestep, "executable", lambda: "ace-synth")
    monkeypatch.setattr(acestep, "ensure_models", lambda pack: tmp_path)
    monkeypatch.setattr(acestep, "run", synthesize)
    config = Music(source="acestep", bpm=115, prompt="Warm piano")
    assert not config.percussion
    assert "percussion" not in config.model_dump(exclude_unset=True)
    assert Music(source="acestep", percussion=True).percussion
    bed = soundtrack(config, 3 * RATE, tmp_path, 10)
    assert bed.shape == (3 * RATE, 2) and np.isfinite(bed).all()
    assert not np.allclose(bed[:, 0], bed[:, 1])
    assert np.max(np.abs(bed[-RATE:])) > 0.01  # Music continues through the padded tail.
    assert bed[0, 1] == 0 and bed[-1, 1] == 0
    assert np.array_equal(soundtrack(config, 3 * RATE, tmp_path, 10), bed)
    assert len(requests) == 1
    assert requests[0]["caption"] == "Warm piano" and requests[0]["lyrics"] == "[Instrumental]"
    assert requests[0]["bpm"] == 115 and requests[0]["duration"] == 10
    assert requests[0]["seed"] == 10 and requests[0]["output_format"] == "wav32"
    soundtrack(config, 3 * RATE, tmp_path, 20)
    assert [r["seed"] for r in requests] == [10, 20]


def test_acestep_missing_binary_and_failed_generation(tmp_path, monkeypatch):
    config = Music(source="acestep")
    monkeypatch.setattr(acestep, "executable", lambda: None)
    with pytest.raises(ValueError, match="--music procedural"):
        soundtrack(config, RATE, tmp_path, 7)
    monkeypatch.setattr(acestep, "executable", lambda: "ace-synth")
    monkeypatch.setattr(acestep, "ensure_models", lambda pack: tmp_path)

    def failed(command):
        raise RuntimeError("out of memory")

    monkeypatch.setattr(acestep, "run", failed)
    with pytest.raises(RuntimeError, match="--music procedural.*out of memory"):
        soundtrack(config, RATE, tmp_path, 7)
    monkeypatch.setattr(acestep, "run", lambda command: None)
    with pytest.raises(RuntimeError, match="no WAV"):
        soundtrack(config, RATE, tmp_path, 7)
    assert not list(tmp_path.rglob("*.wav"))


def test_short_line_with_a_sharp_peak_keeps_voice_level_and_timing():
    # Short, high-crest-factor takes can trigger loudnorm's linear fallback.
    clip = 0.045 * np.sin(2 * np.pi * 440 * clock(2.1))
    clip[len(clip) // 2] = 0.7
    result = process_line(clip, Voice())
    assert len(result) == len(clip)
    assert np.argmax(np.abs(result)) == len(clip) // 2
    assert np.sqrt(np.mean(result**2)) > 0.08


def test_real_loudnorm_two_pass_and_length(tmp_path):
    x = 0.15 * np.sin(2 * np.pi * 440 * clock(4))
    voice = process_line(x, Voice())
    assert len(voice) == len(x)
    assert abs(voice[0]) < 0.01 and abs(voice[-1]) < 0.01
    with pytest.raises(ValueError, match="silent"):
        process_line(np.zeros(RATE), Voice())
    raw = tmp_path / "raw.wav"
    output = tmp_path / "master.wav"
    write_wav(raw, np.stack((voice, voice), axis=1))
    qa = Quality()
    master(raw, output, qa)
    stats = measure(output, target(qa))
    assert abs(stats["input_i"] + 14) < 0.5 and stats["input_tp"] <= -1.5
    assert decode(output, 2).shape == (4 * RATE, 2)
