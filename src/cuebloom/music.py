"""An original seeded electro-pop score. All envelopes use seconds, all notes use MIDI."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from .media import RATE, decode
from .spec import Music

TAU = 2 * math.pi


def db_gain(db: float) -> float:
    return 10 ** (db / 20)


def rms(samples: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(samples), dtype=np.float64))) if samples.size else 0.0


def clock(seconds: float) -> np.ndarray:
    return np.arange(round(seconds * RATE), dtype=np.float64) / RATE


def place(track: np.ndarray, audio: np.ndarray, when: float, gain: float, pan: float = 0) -> None:
    """Mix a mono one-shot into a stereo bus with constant-power panning."""
    offset = round(when * RATE)
    start, stop = max(0, offset), min(len(track), offset + len(audio))
    if start >= stop:
        return
    segment = audio[start - offset : stop - offset] * gain
    track[start:stop, 0] += segment * math.sqrt(1 - pan)
    track[start:stop, 1] += segment * math.sqrt(1 + pan)


def loop(clip: np.ndarray, length: int, crossfade: float) -> np.ndarray:
    """Tile a stereo source, crossfading overlapping samples on a quarter circle."""
    if not len(clip):
        raise ValueError("Empty music clip")
    overlap = min(len(clip) // 2, round(crossfade * RATE))
    angle = np.linspace(0, math.pi / 2, overlap, dtype=np.float32)[:, None]
    out = np.empty((length, 2), dtype=np.float32)
    end = min(len(clip), length)
    out[:end] = clip[:end]
    while end < length:
        if overlap:
            out[end - overlap : end] *= np.cos(angle)
            out[end - overlap : end] += clip[:overlap] * np.sin(angle)
        count = min(length - end, len(clip) - overlap)
        out[end : end + count] = clip[overlap : overlap + count]
        end += count
    return out


def tone(note: int, duration: float, instrument: str) -> np.ndarray:
    t = clock(duration)
    phase = TAU * 440 * 2 ** ((note - 69) / 12) * t
    if instrument == "pad":
        voice = (np.sin(phase * 0.997) + np.sin(phase * 1.003) + 0.25 * np.sin(2 * phase)) / 2
        envelope = np.minimum(1, t / 0.085) * np.minimum(1, (duration - t) / 0.24)
    elif instrument == "bass":
        voice = np.sin(phase) + 0.33 * np.sin(2 * phase) + 0.15 * np.sin(3 * phase)
        envelope = np.minimum(1, t / 0.009) * np.exp(-3 * t)
    else:
        # A bright, quickly decaying FM transient over a soft electric key.
        voice = np.sin(phase + 1.8 * np.sin(phase * 2) * np.exp(-13 * t))
        voice += 0.21 * np.sin(phase * 2.004) + 0.07 * np.sin(phase * 3.003)
        envelope = np.minimum(1, t / 0.004) * np.exp(-5.8 * t)
    return voice * envelope * np.minimum(1, (duration - t) / 0.025)


def score(length: int, beat: float) -> np.ndarray:
    """Eight-bar hook with a breakdown and lift on alternating phrases."""
    # Fmaj9, G6, Em7, Am9, Dm9, G, Cmaj9, C6
    chords = [
        (41, (57, 60, 64, 67)),
        (43, (55, 59, 62, 64)),
        (40, (55, 59, 62, 67)),
        (45, (57, 60, 64, 71)),
        (38, (53, 57, 60, 64)),
        (43, (55, 59, 62, 67)),
        (36, (55, 59, 62, 64)),
        (36, (55, 57, 60, 64)),
    ]
    mix = np.zeros((length, 2), dtype=np.float32)
    for bar in range(math.ceil(length / (4 * beat * RATE))):
        start = 4 * beat * bar
        root, chord = chords[bar % len(chords)]
        bridge = bar % 24 in (12, 13, 14, 15)
        for i, note in enumerate(chord):
            place(
                mix,
                tone(note, 4.4 * beat, "pad"),
                start,
                0.125 if bridge else 0.080,
                -0.7 + i * 0.45,
            )
        if bridge:
            for i, off in enumerate((0, 1.5, 2.5)):
                place(
                    mix,
                    tone(chord[3 - i] + 12, 1.3, "key"),
                    start + off * beat,
                    0.14,
                    0.42 - i * 0.4,
                )
            continue
        if bar % 16 != 0:
            for off, shift, duration in (
                (0, 0, 0.7),
                (0.78, 12, 0.22),
                (1.5, 0, 0.4),
                (2.25, 0, 0.48),
                (3, 0, 0.42),
                (3.53, 12, 0.35),
            ):
                place(mix, tone(root + shift, beat * duration, "bass"), start + off * beat, 0.29)
        pattern = (0, 2, 3, 1, 2) if bar % 2 == 0 else (3, 1, 2, 0, 1)
        rhythm = (0, 0.52, 1.5, 2.27, 3.5)
        if bar // 8 % 2:
            rhythm = (0.27, 1, 1.75, 2.52, 3)
            pattern = pattern[::-1]
        for i, off in enumerate(rhythm):
            when = start + off * beat
            pan = (-1) ** i * 0.38
            pluck = tone(chord[pattern[i]] + (12 if i in (1, 4) else 0), 0.88, "key")
            place(mix, pluck, when, 0.16, pan)
            place(mix, pluck, when + 0.75 * beat, 0.048, -pan)
            place(mix, pluck, when + 1.5 * beat, 0.019, pan)
        if bar % 8 in (2, 3, 6, 7):
            for off in (0.5, 1.5, 2.5, 3.5):
                for note in chord[:3]:
                    place(mix, tone(note, 0.28, "key"), start + beat * off, 0.067, 0.16)
    return mix


def drums(track: np.ndarray, beat: float, rng: np.random.Generator) -> None:
    t = clock(0.36)
    kick = np.sin(TAU * (51 * t + 3.2 * (1 - np.exp(-47 * t)))) * np.exp(-12 * t)
    kick *= np.minimum(1, t * 530)
    t = clock(0.19)
    for b in range(math.ceil(len(track) / (RATE * beat))):
        when = b * beat
        if b % 64 < 4 or b % 96 in range(48, 56):
            continue
        place(track, kick, when, 0.45 if b % 4 == 0 else 0.39)
        noise = rng.standard_normal(len(t))
        high = np.diff(noise, prepend=0)
        hat = high * np.exp(-42 * t)
        place(track, hat, when + beat * 0.5, 0.034, 0.35)
        if b % 4 in (1, 3):
            clap = np.convolve(noise, np.ones(8) / 8, mode="same")
            clap -= np.convolve(noise, np.ones(41) / 41, mode="same")
            bursts = sum(np.exp(-(((t - delay) / 0.005) ** 2)) for delay in (0.005, 0.016, 0.026))
            place(track, clap * (bursts + 0.8 * np.exp(-22 * t)), when - 0.008, 0.29, -0.11)
        if b % 16 >= 8:
            tambo = (np.sin(TAU * 5270 * t) + np.sin(TAU * 7510 * t) + high) * np.exp(-52 * t)
            place(track, tambo, when + 0.766 * beat, 0.018, -0.53)


def soundtrack(
    config: Music, length: int, root: Path, seed: int, cache: Path | None = None
) -> np.ndarray:
    beat = 60 / config.bpm
    if config.source == "off":
        return np.zeros((length, 2), dtype=np.float32)
    if config.source == "procedural":
        bed = score(length, beat)
    else:
        if config.source == "acestep":
            from .acestep import generate

            clip = generate(config, seed, length, cache or root / ".cuebloom-cache")
        else:
            clip = decode(root / config.file, 2)
        bed = loop(clip, length, config.crossfade)
        bed *= 0.14 / max(rms(bed), 1e-6)
    if config.percussion:
        drums(bed, beat, np.random.default_rng(seed))
    bed *= db_gain(config.level_db) / max(rms(bed), 1e-6)
    fade = min(round(0.18 * RATE), length // 2)
    tail = min(round(1.4 * RATE), length // 2)
    bed[:fade] *= np.linspace(0, 1, fade)[:, None]
    bed[-tail:] *= np.linspace(1, 0, tail)[:, None]
    return bed
