"""Sidechain the music, retain stems for independent QA, master in two passes."""

from pathlib import Path

import numpy as np

from .effects import effects
from .media import RATE, decode, ffmpeg, measure, write_wav
from .music import rms, soundtrack
from .spec import Duck, Quality
from .timeline import Timeline


def voice_margin(voice: np.ndarray, music: np.ndarray) -> float:
    """RMS separation over 50 ms bins with narration above -40 dBFS."""
    if len(music) != len(voice):
        raise ValueError("Stem lengths differ")
    size = RATE // 20
    n = len(voice) // size
    bins = voice[: n * size].reshape(n, size)
    speaking = np.mean(bins**2, axis=1) >= 1e-4
    if not speaking.any():
        raise ValueError("No active narration in the voice stem")
    bed = music[: n * size].reshape(n, size, 2)
    return float(20 * np.log10(rms(bins[speaking]) / max(rms(bed[speaking]), 1e-9)))


def duck_music(folder: Path, duck: Duck) -> None:
    options = ":".join(f"{key}={value}" for key, value in duck.model_dump().items())
    ffmpeg(
        "-i",
        folder / "bed.wav",
        "-i",
        folder / "voice.wav",
        "-filter_complex",
        f"[0:a][1:a]sidechaincompress={options}[ducked]",
        "-map",
        "[ducked]",
        "-ar",
        str(RATE),
        "-ac",
        "2",
        "-c:a",
        "pcm_f32le",
        folder / "music.wav",
    )


def target(qa: Quality) -> str:
    return f"loudnorm=I={qa.lufs}:TP={qa.peak}:LRA={qa.lra}"


def master(source: Path, output: Path, qa: Quality) -> None:
    params = target(qa)
    info = measure(source, params)
    if not np.isfinite(list(info.values())).all():
        raise ValueError("Cannot normalize silent audio. Provide a longer audible line.")
    apply = (
        f"{params}:measured_I={info['input_i']}:measured_TP={info['input_tp']}"
        f":measured_LRA={info['input_lra']}:measured_thresh={info['input_thresh']}"
        f":offset={info['target_offset']}:linear=true"
    )
    ffmpeg("-i", source, "-af", apply, "-ac", "2", "-ar", str(RATE), "-c:a", "pcm_f32le", output)


def build_audio(movie: Timeline, root: Path, folder: Path, cache: Path | None = None) -> None:
    print("  Mixing · 48 kHz stereo", flush=True)
    project = movie.project
    bed = soundtrack(project.music, movie.samples, root, project.seed, cache)
    write_wav(folder / "bed.wav", bed)
    duck_music(folder, project.music.duck)
    music = decode(folder / "music.wav", 2)
    voice = decode(folder / "voice.wav")
    mix = voice[:, None] + music + effects(movie)
    # Leave room for intersample peaks when AAC reconstructs sharp transients.
    # The soft knee approaches 0.60 (-4.4 dBFS) before the two-pass master.
    knee = 0.45
    hot = np.abs(mix) > knee
    mix[hot] = np.sign(mix[hot]) * (knee + 0.15 * np.tanh((np.abs(mix[hot]) - knee) / 0.15))
    write_wav(folder / "mix.wav", mix)
    master(folder / "mix.wav", folder / "master.wav", project.qa)
    (folder / "bed.wav").unlink()
    (folder / "mix.wav").unlink()
