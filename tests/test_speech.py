import asyncio
from pathlib import Path

import pytest

from cuebloom.captions import Word, active, check_words, group, punctuate
from cuebloom.spec import Captions, Headline, Voice
from cuebloom.speech import Edge
from cuebloom.timeline import resolve


def test_chunking_punctuation_active_word_and_long_final_tail():
    scene = Headline(kind="headline", title="Grow", say="Go! Grow a tree.")
    words = [
        Word(text=text, start=0.1 + i * 0.3, end=0.3 + i * 0.3)
        for i, text in enumerate(["Go", "Grow", "a", "tree"])
    ]
    check_words(scene.script, words, 2.9)
    assert punctuate(scene.script, words) == ["GO!", "GROW", "A", "TREE."]
    cues = group(scene, words, 2.9, Captions())
    assert [(c.first, c.stop) for c in cues] == [(0, 1), (1, 3), (3, 4)]
    assert active(cues, words, 0) is None
    assert active(cues, words, 0.75) == (cues[1], 2)
    assert active(cues, words, 2.89) == (cues[2], 3)
    assert active(cues, words, 2.9) is None
    assert resolve("Grow", words, 2.9) == 0.4
    with pytest.raises(ValueError, match="boundary"):
        resolve("unspoken", words, 2.9)


def test_word_and_chunk_validation():
    scene = Headline(kind="headline", title="Say it", say="Go now!", chunks=[1])
    words = [Word(text="Go", start=0.1, end=0.3), Word(text="now", start=0.4, end=0.7)]
    with pytest.raises(ValueError, match="chunks"):
        group(scene, words, 1, Captions())
    with pytest.raises(ValueError, match="differ"):
        check_words("Go later!", words, 1)
    with pytest.raises(ValueError, match="timing"):
        check_words("Go now!", words, 0.2)


def test_edge_settings_timestamps_spelling_and_cache(monkeypatch, tmp_path: Path):
    calls = []

    class Communicate:
        def __init__(self, *args, **kwargs):
            calls.append((args, kwargs))

        async def stream(self):
            yield dict(type="audio", data=b"provider response")
            yield dict(type="WordBoundary", text="A", offset=1_000_000, duration=2_000_000)
            yield dict(type="WordBoundary", text="2", offset=4_000_000, duration=2_000_000)

    monkeypatch.setattr("edge_tts.Communicate", Communicate)
    edge = Edge(Voice(provider="edge"), tmp_path)
    scene = Headline(kind="headline", title="Test", say="{code}!", code="A2")
    audio, words = edge.synthesize(scene)
    assert words[0].start == 0.1 and words[1].end == 0.6
    assert audio.read_bytes() == b"provider response"
    assert calls == [
        (
            ("A 2!", "en-US-AvaNeural"),
            dict(rate="+8%", pitch="+0Hz", volume="+0%", boundary="WordBoundary"),
        )
    ]
    assert edge.synthesize(scene) == (audio, words)
    assert len(calls) == 1
    Edge(Voice(provider="edge", rate="+1%"), tmp_path).synthesize(scene)
    assert len(calls) == 2


def test_empty_tts_is_not_cached(tmp_path, monkeypatch):
    async def empty(self):
        await asyncio.sleep(0)
        yield {"type": "audio", "data": b""}

    monkeypatch.setattr("edge_tts.Communicate.stream", empty)
    with pytest.raises(RuntimeError, match="WordBoundary"):
        Edge(Voice(provider="edge"), tmp_path).synthesize(
            Headline(kind="headline", title="Test", say="Hi!")
        )
    assert not list(tmp_path.iterdir())
