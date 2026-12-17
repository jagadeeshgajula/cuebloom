"""Single-line speech providers and sample-accurate processing."""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import tempfile
from collections.abc import Callable
from functools import cached_property
from pathlib import Path
from typing import Protocol

import numpy as np
from pydantic import TypeAdapter

from .captions import Word, check_words
from .kokoro import SAMPLE_RATE, Synthesizer
from .media import RATE, decode, filter_mono, write_wav
from .models import PACKS
from .spec import Scene, Voice

WORD_LIST = TypeAdapter(list[Word])


class Provider(Protocol):
    def synthesize(self, scene: Scene) -> tuple[Path, list[Word]]: ...


class Recorded:
    """A local take with a sibling JSON word track, usable entirely offline."""

    def __init__(self, root: Path):
        self.root = root

    def synthesize(self, scene: Scene) -> tuple[Path, list[Word]]:
        if not scene.take:
            raise ValueError("The recorded provider needs a take file for each scene")
        audio = self.root / scene.take
        return audio, WORD_LIST.validate_json(audio.with_suffix(".json").read_bytes())


def cached_take(
    cache: Path, key: str, filename: str, generate: Callable[[Path], list[Word]]
) -> tuple[Path, list[Word]]:
    entry = cache / hashlib.sha256(key.encode()).hexdigest()
    if not entry.exists():
        cache.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=cache) as temp:
            pending = Path(temp) / "take"
            pending.mkdir()
            words = generate(pending / filename)
            (pending / "words.json").write_bytes(WORD_LIST.dump_json(words))
            try:
                pending.rename(entry)
            except OSError:
                if not entry.is_dir():  # A concurrent render may have published this take.
                    raise
    return entry / filename, WORD_LIST.validate_json((entry / "words.json").read_bytes())


class Kokoro:
    def __init__(self, voice: Voice, cache: Path):
        self.voice = voice
        self.cache = cache

    @cached_property
    def engine(self) -> Synthesizer:
        return Synthesizer(self.voice.name)

    def synthesize(self, scene: Scene) -> tuple[Path, list[Word]]:
        key = json.dumps(
            ["kokoro-v2", scene.say, scene.code, self.voice.name, self.voice.rate, PACKS["kokoro"]]
        )

        def generate(path: Path) -> list[Word]:
            samples, words = self.engine.synthesize(scene, 1 + int(self.voice.rate[:-1]) / 100)
            check_words(scene.script, words, len(samples) / SAMPLE_RATE)
            write_wav(path, samples, rate=SAMPLE_RATE)
            return words

        return cached_take(self.cache, key, "line.wav", generate)


def edge_module():
    try:
        import edge_tts
    except ImportError as exc:
        raise RuntimeError(
            "Install the optional cuebloom[edge] extra for Microsoft voices, "
            "or use --voice af_heart for local narration."
        ) from exc
    return edge_tts


class Edge:
    def __init__(self, voice: Voice, cache: Path):
        self.voice = voice
        self.cache = cache

    async def _request(self, script: str, audio: Path) -> list[Word]:
        tts = edge_module().Communicate(
            script,
            self.voice.name,
            rate=self.voice.rate,
            pitch=self.voice.pitch,
            volume=self.voice.volume,
            boundary="WordBoundary",
        )
        words = []
        with audio.open("wb") as stream:
            async for part in tts.stream():
                if part["type"] == "audio":
                    stream.write(part["data"])
                elif part["type"] == "WordBoundary":
                    words.append(
                        Word(
                            text=part["text"],
                            start=part["offset"] / 1e7,
                            end=(part["offset"] + part["duration"]) / 1e7,
                        )
                    )
        if not words or not audio.stat().st_size:
            raise ValueError("Missing audio or WordBoundary events")
        return words

    def synthesize(self, scene: Scene) -> tuple[Path, list[Word]]:
        key = json.dumps(
            [
                scene.script,
                self.voice.name,
                self.voice.rate,
                self.voice.pitch,
                self.voice.volume,
                edge_module().__version__,
            ]
        )

        def generate(path: Path) -> list[Word]:
            try:
                return asyncio.run(self._request(scene.script, path))
            except Exception as exc:
                raise RuntimeError(
                    f"Edge speech ({self.voice.name}) failed: {exc}. "
                    "Check network access, try --voice af_heart, or supply recorded takes."
                ) from exc

        return cached_take(self.cache, key, "line.mp3", generate)


def provider_for(voice: Voice, root: Path, cache: Path) -> Provider:
    if voice.provider == "recorded":
        return Recorded(root)
    if voice.provider == "edge":
        return Edge(voice, cache)
    return Kokoro(voice, cache)


def process_line(samples: np.ndarray, voice: Voice) -> np.ndarray:
    length = len(samples)
    if length < RATE * 0.1 or np.max(np.abs(samples)) < 1e-5:
        raise ValueError("Speech take is empty, silent or too short")
    fade = min(length // 2, round(RATE * voice.fade_ms / 1000))
    filters = []
    if fade:
        filters += [f"afade=t=in:ns={fade}", f"afade=t=out:ss={length - fade}:ns={fade}"]
    # Dynamic loudnorm needs a three-second first window. Repeat shorter
    # takes for analysis so silent padding doesn't bias the measured level.
    copies = math.ceil(3 * RATE / length)
    if copies > 1:
        filters.append(f"aloop=loop={copies - 1}:size={length}")
    filters += [
        f"aresample={RATE}",
        f"loudnorm=I={voice.lufs}:TP={voice.peak}:LRA={voice.lra}:linear=false",
    ]
    result = filter_mono(samples, ",".join(filters))
    if abs(len(result) - copies * length) > RATE * 0.01 or not np.isfinite(result).all():
        raise ValueError("Speech processing changed duration or produced invalid samples")
    return np.pad(result[:length], (0, max(0, length - len(result))))


def speak(provider: Provider, scene: Scene, voice: Voice) -> tuple[np.ndarray, list[Word]]:
    path, words = provider.synthesize(scene)
    audio = decode(path)
    check_words(scene.script, words, len(audio) / RATE)
    return process_line(audio, voice), words
