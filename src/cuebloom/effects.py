"""One-shots share the exact cue positions used by the renderer."""

import numpy as np

from .music import TAU, clock, db_gain, place
from .spec import Signature
from .timeline import Timeline


def pop() -> np.ndarray:
    t = clock(0.11)
    snap = np.sin(TAU * (600 * t + 45 * (1 - np.exp(-40 * t)))) * np.exp(-t / 0.012)
    return snap + 0.55 * np.sin(TAU * 220 * t) * np.exp(-t / 0.03)


def chime(track: np.ndarray, at: float, notes: list[float], level: float) -> None:
    t = clock(1.7)
    for i, hz in enumerate(notes):
        bell = np.sin(TAU * hz * t) + 0.3 * np.sin(TAU * hz * 2 * t) * np.exp(-4 * t)
        bell *= np.minimum(1, t / 0.004) * np.exp(-3.4 * t)
        pan = 0.48 if i % 2 else -0.48
        place(track, bell, at + 0.115 * i, level, pan)
        place(track, bell, at + 0.115 * i + 0.215, level * 0.2, -pan)


def effects(movie: Timeline) -> np.ndarray:
    track = np.zeros((movie.samples, 2), dtype=np.float32)
    rng = np.random.default_rng(movie.project.seed)
    chime(track, 0.03, [784, 988, 1175], 0.046)
    for scene, cue in zip(movie.project.scenes, movie.lines, strict=True):
        if cue is not movie.lines[0] and scene.transition != "cut":
            t = clock(0.42)
            noise = rng.normal(size=len(t))
            air = np.convolve(noise, np.ones(13) / 13, mode="same")
            air -= np.convolve(noise, np.ones(66) / 66, mode="same")
            whoosh = air * np.sin(np.pi * t / 0.42) ** 2
            place(track, whoosh, cue.start - 0.29, 0.105, -0.35)
            place(track, whoosh, cue.start - 0.24, 0.075, 0.35)
        for tap in cue.taps:
            place(track, pop(), cue.start + tap, 0.14)
        if scene.code and "{code}" in scene.say:
            start = len(scene.say.split("{code}")[0].split())
            for word in cue.words[start : start + len(scene.code)]:
                place(track, pop(), cue.start + word.start, 0.047)
        if cue.burst is not None:
            when = cue.start + cue.burst
            t = clock(0.85)
            boom = np.sin(TAU * (55 * t + 5 * (1 - np.exp(-18 * t)))) * np.exp(-5 * t)
            place(track, boom, when, 0.18)
            chime(track, when, [1046.5, 1318.5, 1568], 0.067)
            for _ in range(22):
                t = clock(0.26)
                ping = np.sin(TAU * rng.uniform(2100, 5100) * t) * np.exp(-22 * t)
                place(track, ping, when + rng.uniform(0, 1.55), 0.015, rng.uniform(-0.9, 0.9))
        if isinstance(scene, Signature):
            chime(track, cue.end - 0.32, [523.25, 659.25, 784, 1046.5], 0.106)
    return track * db_gain(movie.project.music.effects_db)
