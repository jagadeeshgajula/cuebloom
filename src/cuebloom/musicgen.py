"""Optional CPU-only MusicGen adapter. No model downloads on the basic path."""

from __future__ import annotations

import numpy as np

from .media import RATE, ffmpeg, pcm
from .spec import Music


def generate(config: Music, seed: int) -> np.ndarray:
    try:
        import torch
        from transformers import AutoProcessor, MusicgenForConditionalGeneration
    except ImportError as exc:
        raise ValueError("Install cuebloom[musicgen] or use --music procedural") from exc

    model_id = "facebook/musicgen-small"
    torch.manual_seed(seed)
    processor = AutoProcessor.from_pretrained(model_id)
    model = MusicgenForConditionalGeneration.from_pretrained(model_id, use_safetensors=True)
    model = model.to(device="cpu", dtype=torch.float32).eval()
    inputs = processor(text=[config.prompt], padding=True, return_tensors="pt")
    with torch.inference_mode():
        waveform = model.generate(
            **inputs,
            do_sample=True,
            max_new_tokens=config.tokens,
            guidance_scale=config.guidance,
            temperature=config.temperature,
            top_k=config.top_k,
        )[0, 0].numpy()
    rate = str(model.config.audio_encoder.sampling_rate)
    raw = ffmpeg(
        "-f",
        "f32le",
        "-ar",
        rate,
        "-ac",
        "1",
        "-i",
        "-",
        "-ar",
        str(RATE),
        "-ac",
        "2",
        "-f",
        "f32le",
        "-",
        data=pcm(waveform),
    )
    return np.frombuffer(raw.stdout, dtype="<f4").reshape(-1, 2)
