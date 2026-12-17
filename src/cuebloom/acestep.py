"""Generate a stereo instrumental offline with the ace-synth CLI from acestep.cpp."""

from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import tempfile
from pathlib import Path

import numpy as np
from filelock import FileLock

from .media import RATE, decode, run
from .models import PACKS, ensure_models
from .spec import Music


def executable() -> str | None:
    return shutil.which(os.environ.get("CUEBLOOM_ACE_SYNTH", "ace-synth"))


def read_clip(path: Path) -> np.ndarray:
    clip = decode(path, 2)
    if len(clip) < RATE or not np.isfinite(clip).all() or np.max(np.abs(clip)) < 1e-5:
        raise ValueError("Invalid ACE-Step audio. Try another prompt or --music procedural.")
    # The model may finish the song early and pad the requested duration with
    # low-level noise. Trim only the edges so the mixer can crossfade.
    size = RATE // 10
    bins = clip[: len(clip) // size * size].reshape(-1, size, 2)
    power = np.mean(bins**2, axis=(1, 2))
    active = np.flatnonzero(power > power.max() * 1e-4)  # Within 40 dB of the loudest bin.
    if len(active) < 10:
        raise ValueError(
            "Too little audible ACE-Step music. Try another prompt or --music procedural."
        )
    return clip[active[0] * size : (active[-1] + 1) * size]


def generate(config: Music, seed: int, length: int, cache: Path) -> np.ndarray:
    # Direct text-to-music inference avoids a separate language model. Bound
    # memory on long films and let the mixer loop the clip where necessary.
    request = {
        "caption": config.prompt,
        "lyrics": "[Instrumental]",
        "vocal_language": "unknown",
        "bpm": round(config.bpm),
        "timesignature": "4",
        "duration": min(60, max(10, math.ceil(length / RATE))),
        "seed": seed % (2**32),
        "output_format": "wav32",
    }
    key = json.dumps([request, PACKS["acestep"]], sort_keys=True)
    cached = cache / f"acestep-{hashlib.sha256(key.encode()).hexdigest()}.wav"
    cache.mkdir(parents=True, exist_ok=True)
    with FileLock(str(cached) + ".lock"):
        if cached.is_file():
            return read_clip(cached)
        binary = executable()
        if not binary:
            raise ValueError(
                "ACE-Step needs ace-synth from https://github.com/ServeurpersoCom/acestep.cpp "
                "on PATH and 'cuebloom setup acestep'. Use --music procedural for instant music."
            )
        folder = ensure_models("acestep")
        print(f"  ACE-Step · generating {request['duration']} seconds locally", flush=True)
        with tempfile.TemporaryDirectory(dir=cache) as temp:
            path = Path(temp) / "bed.json"
            path.write_text(json.dumps(request), encoding="utf-8")
            try:
                run([binary, "--models", str(folder), "--request", str(path)])
            except (OSError, RuntimeError) as exc:
                raise RuntimeError(
                    f"ace-synth failed. Check the build or use --music procedural. {exc}"
                ) from exc
            # ace-synth numbers variants starting at zero beside the request.
            result = path.with_name("bed0.wav")
            if not result.is_file():
                raise RuntimeError(
                    "ace-synth produced no WAV. Check the build or use --music procedural."
                )
            clip = read_clip(result)
            result.replace(cached)
            return clip
