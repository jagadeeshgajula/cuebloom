"""FFmpeg I/O. Floating-point PCM in memory, 48 kHz WAV at the stage boundaries."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

import numpy as np

RATE = 48_000


def digest(path: Path) -> str:
    sha = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1 << 20), b""):
            sha.update(block)
    return sha.hexdigest()


def run(command: list[str], data: bytes | None = None) -> subprocess.CompletedProcess:
    result = subprocess.run(command, input=data, capture_output=True)
    if result.returncode:
        raise RuntimeError(result.stderr.decode(errors="replace").strip()[-1500:])
    return result


def ffmpeg(
    *args: str | Path, data: bytes | None = None, log="error"
) -> subprocess.CompletedProcess:
    return run(
        ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", log, "-y", *map(str, args)], data
    )


def pcm(samples: np.ndarray) -> bytes:
    if not np.isfinite(samples).all():
        raise ValueError("Non-finite audio samples")
    return samples.astype("<f4", copy=False).tobytes()


def decode(path: Path, channels: int = 1) -> np.ndarray:
    raw = ffmpeg(
        "-i", path, "-vn", "-af", f"aresample={RATE}", "-ac", str(channels), "-f", "f32le", "-"
    ).stdout
    samples = np.frombuffer(raw, dtype="<f4")
    return samples if channels == 1 else samples.reshape(-1, channels)


def write_wav(path: Path, samples: np.ndarray, rate: int = RATE) -> None:
    channels = 1 if samples.ndim == 1 else samples.shape[1]
    ffmpeg(
        "-f",
        "f32le",
        "-ar",
        str(rate),
        "-ac",
        str(channels),
        "-i",
        "-",
        "-c:a",
        "pcm_f32le",
        path,
        data=pcm(samples),
    )


def filter_mono(samples: np.ndarray, filters: str) -> np.ndarray:
    raw = ffmpeg(
        "-f",
        "f32le",
        "-ar",
        str(RATE),
        "-ac",
        "1",
        "-i",
        "-",
        "-af",
        filters,
        "-ar",
        str(RATE),
        "-ac",
        "1",
        "-f",
        "f32le",
        "-",
        data=pcm(samples),
    )
    return np.frombuffer(raw.stdout, dtype="<f4")


def probe(path: Path) -> dict:
    result = run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)]
    )
    return json.loads(result.stdout)


def measure(path: Path, target: str) -> dict[str, float]:
    result = ffmpeg(
        "-i", path, "-vn", "-af", target + ":print_format=json", "-f", "null", "-", log="info"
    )
    log = result.stderr.decode(errors="replace")
    info = json.loads(log[log.rindex("{") : log.rindex("}") + 1])
    return {
        key: float(info[key])
        for key in ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")
    }
