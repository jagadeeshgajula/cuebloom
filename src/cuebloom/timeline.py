"""Compile word events, sample-counted speech and artwork cues onto one clock."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from .captions import Chunk, Word, group, tokens
from .media import RATE, write_wav
from .spec import Celebration, Model, Project, Walkthrough
from .speech import Edge, Recorded, speak


class Cue(Model):
    start: float
    duration: float
    words: list[Word]
    chunks: list[Chunk]
    taps: list[float]
    burst: float | None = None

    @property
    def end(self) -> float:
        return self.start + self.duration


class Timeline(Model):
    project: Project
    lines: list[Cue]
    frames: int

    @property
    def duration(self) -> float:
        return self.frames / self.project.video.fps

    @property
    def samples(self) -> int:
        return round(self.duration * RATE)

    @classmethod
    def read(cls, path: Path) -> Timeline:
        return cls.model_validate_json(path.read_bytes())


def resolve(at: str | float, words: list[Word], duration: float) -> float:
    if isinstance(at, str):
        for word in words:
            if tokens(word.text) == tokens(at):
                return word.start
        raise ValueError(f"No boundary for {at!r}. Use a spoken word or seconds.")
    if not 0 <= at < duration:
        raise ValueError(f"Cue at {at}s is outside {duration:.2f}s line")
    return at


def compile_timeline(project: Project, root: Path, folder: Path, cache: Path) -> Timeline:
    voice = project.voice
    provider = Edge(voice, cache) if voice.provider == "edge" else Recorded(root)
    lines, parts = [], []
    cursor = round(voice.lead * RATE)
    for i, scene in enumerate(project.scenes, 1):
        print(f"  Speech {i}/{len(project.scenes)} · {scene.kind}", flush=True)
        try:
            samples, words = speak(provider, scene, voice)
            duration = len(samples) / RATE
            taps = []
            burst = None
            if isinstance(scene, Walkthrough):
                taps = [resolve(t.at, words, duration) for t in scene.taps]
            if isinstance(scene, Celebration):
                burst = resolve(scene.at, words, duration)
            chunks = group(scene, words, duration, project.captions)
        except (OSError, ValueError, RuntimeError) as exc:
            raise ValueError(f"Scene {i}: {exc}") from exc
        lines.append(
            Cue(
                start=cursor / RATE,
                duration=duration,
                words=words,
                chunks=chunks,
                taps=taps,
                burst=burst,
            )
        )
        parts.append((cursor, samples))
        gap = voice.gap if scene.gap is None else scene.gap
        cursor += len(samples) + round(RATE * gap)

    frames = math.ceil((lines[-1].end + voice.tail) * project.video.fps)
    movie = Timeline(project=project, lines=lines, frames=frames)
    track = np.zeros(movie.samples, dtype=np.float32)
    for start, samples in parts:
        track[start : start + len(samples)] = samples
    write_wav(folder / "voice.wav", track)
    (folder / "timeline.json").write_text(movie.model_dump_json(indent=2), encoding="utf-8")
    return movie
