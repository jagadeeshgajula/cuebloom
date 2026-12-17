import hashlib
import io
import json

import numpy as np
import pytest

from cuebloom import models
from cuebloom.kokoro import Synthesizer
from cuebloom.spec import Headline, Voice
from cuebloom.speech import Kokoro, speak


def test_setup_checks_hash_before_replacing_and_reuses_files(tmp_path, monkeypatch):
    monkeypatch.setenv("CUEBLOOM_MODELS", str(tmp_path))
    url = "https://example.org/voice.bin"
    sha = hashlib.sha256(b"verified").hexdigest()
    monkeypatch.setitem(models.PACKS, "test", {url: sha})
    path = tmp_path / "test/voice.bin"
    path.parent.mkdir()
    path.write_bytes(b"old version")
    replies = iter([b"incomplete", b"verified"])
    monkeypatch.setattr(models, "urlopen", lambda url, timeout: io.BytesIO(next(replies)))
    with pytest.raises(ValueError, match="SHA-256"):
        models.ensure_models("test", download=True)
    assert list(path.parent.iterdir()) == [path] and path.read_bytes() == b"old version"
    models.ensure_models("test", download=True)
    assert path.read_bytes() == b"verified"
    assert models.ensure_models("test", download=True) == path.parent


@pytest.fixture
def local_models(tmp_path, monkeypatch):
    """Synthetic English lexicon and duration graph. No external files or network."""
    data = {
        "gold": {
            "that": {"DEFAULT": "t"},
            "this": {"DEFAULT": "ðɪs", "None": "ðˈɪs"},
            "A": "a",
            "F": "f",
            "X": "ks",
            "two": "b",
            "go": "g",
        },
        "silver": {},
        "graphemes": "n",
        "max_steps": 64,
        "kokoro_vocab": {c: i for i, c in enumerate("tsabgfkzᵻ: ,!", 1)},
    }
    (tmp_path / "misaki-en_us-g2p.json").write_text(json.dumps(data))
    np.zeros((510, 256), dtype="<f4").tofile(tmp_path / "af_heart.bin")
    monkeypatch.setattr("cuebloom.kokoro.ensure_models", lambda pack: tmp_path)
    calls = []

    class Model:
        def run(self, outputs, inputs):
            calls.append(inputs)
            ids = inputs["input_ids"]
            assert ids.size <= 512
            # Different lengths for the leading boundary, phones and punctuation.
            frames = np.ones(ids.shape, dtype=np.float32)
            frames[0, 0] = 6
            frames[0, 1] = 3.8
            audio = np.sin(np.arange(int(np.rint(frames).sum()) * 600) * 0.1)
            return audio.astype(np.float32), frames

    monkeypatch.setattr("onnxruntime.InferenceSession", lambda *args, **kwargs: Model())
    return calls


def test_lexicon_precedes_spelling_and_rejects_oversized_g2p_input(local_models):
    engine = Synthesizer("af_heart")
    assert engine.pronounce("GO") == "g"
    assert engine.pronounce("This") == "ðˈɪs"
    assert engine.pronounce("AA") == "a a"
    with pytest.raises(ValueError, match="too long for Misaki"):
        engine.pronounce("n" * 63)
    assert not local_models


def test_unknown_word_decodes_after_start_and_bos(local_models, monkeypatch):
    engine = Synthesizer("af_heart")
    engine.data.update(start_id=2, bos_id=1, eos_id=2, unknown_id=3, phonemes="____ɡo")
    steps = iter([4, 5, 2])

    def decode(outputs, inputs):
        assert outputs == ["logits"]
        assert inputs["input_ids"].tolist() == [[1, 0, 0, 2]]
        sequence = inputs["decoder_input_ids"][0].tolist()
        assert sequence == [2, 1, 4, 5][: len(sequence)]
        return [np.eye(6)[[next(steps)]][None, :]]

    monkeypatch.setattr(engine.g2p, "run", decode)
    assert engine.pronounce("Nn") == "ɡo"


@pytest.mark.parametrize(
    ("last", "suffix", "phones"),
    [("2", "’s", "bz"), ("A", "'s", "az"), ("X", "’s", "ksᵻz"), ("F", "'S", "fs")],
)
def test_possessive_code_has_one_event_per_character(last, suffix, phones, tmp_path, local_models):
    scene = Headline(kind="headline", title="Code", say="Go {code}" + suffix + "!", code="A" + last)
    provider = Kokoro(Voice(), tmp_path / "cache")
    assert list(provider.engine.pronunciations(scene))[-1] == (last + suffix, phones, "!")
    _, words = provider.synthesize(scene)
    assert [w.text for w in words] == ["Go", "A", last + suffix]


def test_predicted_durations_contractions_code_and_cache(tmp_path, local_models):
    voice = Voice()
    scene = Headline(kind="headline", title="Code", say="That’s {code}!", code="a2")
    provider = Kokoro(voice, tmp_path / "cache")
    audio, words = speak(provider, scene, voice)
    assert [w.text for w in words] == ["That’s", "a", "2"]
    assert [w.start for w in words] == pytest.approx([4 / 40, 11 / 40, 14 / 40])
    assert [w.end for w in words] == pytest.approx([9 / 40, 12 / 40, 15 / 40])
    assert len(audio) == 19 * 1200  # 24 kHz to 48 kHz
    assert local_models[0]["speed"].item() == pytest.approx(1.08)
    assert speak(Kokoro(voice, tmp_path / "cache"), scene, voice)[1] == words
    assert len(local_models) == 1
    Kokoro(Voice(rate="-10%"), tmp_path / "cache").synthesize(scene)
    assert local_models[1]["speed"].item() == pytest.approx(0.9)


def test_long_line_splits_at_word_boundaries(local_models):
    scene = Headline(kind="headline", title="Test", say=" ".join(["22"] * 160))
    audio, words = Synthesizer("af_heart").synthesize(scene, 1)
    assert len(local_models) == 2
    assert len(words) == 160
    assert all(a.end <= b.start for a, b in zip(words, words[1:], strict=False))
    assert words[-1].end <= len(audio) / 24000


def test_invalid_durations_never_cached(tmp_path, local_models, monkeypatch):
    provider = Kokoro(Voice(), tmp_path / "cache")
    monkeypatch.setattr(provider.engine.model, "run", lambda *args: (np.ones(600), np.ones(2)))
    with pytest.raises(ValueError, match="durations"):
        provider.synthesize(Headline(kind="headline", title="Test", say="Go!"))
    assert not list((tmp_path / "cache").iterdir())
