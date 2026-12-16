import numpy as np
import pytest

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
