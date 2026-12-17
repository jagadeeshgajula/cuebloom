"""Pinned public audio files. Only the explicit setup command uses the network."""

from __future__ import annotations

import os
import shutil
import tempfile
from http.client import HTTPException
from pathlib import Path
from urllib.request import urlopen

from .media import digest

KOKORO = (
    "https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX-timestamped/"
    "resolve/dd4401a9add81ac692d20e240d22ec9dda82cc29"
)
MISAKI = (
    "https://huggingface.co/nekwo/misaki-en-us-g2p-onnx/"
    "resolve/4b3a605d2f605318ab4f762ab9855c44106528b7"
)
ACESTEP = (
    "https://huggingface.co/Serveurperso/ACE-Step-1.5-GGUF/"
    "resolve/666ac70204440867d8c01ba4b119cc79c95b370a"
)
VOICES = {
    "af_heart": "d583ccff3cdca2f7fae535cb998ac07e9fcb90f09737b9a41fa2734ec44a8f0b",
    "af_bella": "f69d836209b78eb8c66e75e3cda491e26ea838a3674257e9d4e5703cbaf55c8b",
    "af_sarah": "4409fbc125afabacc615d94db5398d847006a737b0247d6892b7a9a0007a2f0a",
    "am_michael": "1d1f21dd8da39c30705cd4c75d039d265e9bc4a2a93ed09bc9e1b1225eb95ba1",
}

# The Misaki JSON also supplies the matching Kokoro v1 phoneme vocabulary.
PACKS = {
    "kokoro": {
        f"{KOKORO}/onnx/model_quantized.onnx": "c0c02b3299fd97c34ea92a98e6d41eaa1a739c8f77bf685aac34bd7b34c1132c",
        f"{MISAKI}/misaki-en_us-g2p.json": "8a8e3350713b0a00102425a5d5bd6b58b34854c74a3e8d837589f55212c51658",
        f"{MISAKI}/misaki-en_us-g2p.onnx": "757759c3e3ccb0bf59c379b1671c9834a27543ceaefd6846850823633b9665a1",
        **{f"{KOKORO}/voices/{name}.bin": sha for name, sha in VOICES.items()},
    },
    "acestep": {
        f"{ACESTEP}/Qwen3-Embedding-0.6B-Q8_0.gguf": "972f23255e46adfe744a0eb9a0039f3c63988f65753b0968d776e8b27168c321",
        f"{ACESTEP}/acestep-v15-turbo-Q8_0.gguf": "288f708a61cfc241013a98a62f98ba331f83fe34d0d3559acdd9b0f6a2f7cd6b",
        f"{ACESTEP}/vae-BF16.gguf": "0599862ac5d15cd308e1d2e368373aea6c02e25ebd1737ad4a4562a0901b0ef8",
    },
}


def model_dir(pack: str) -> Path:
    root = os.environ.get("CUEBLOOM_MODELS", "~/.cache/cuebloom/models")
    return Path(root).expanduser().resolve() / pack


def ensure_models(pack: str, *, download: bool = False) -> Path:
    folder = model_dir(pack)
    for url, sha in PACKS[pack].items():
        path = folder / url.rsplit("/", 1)[1]
        if path.is_file() and digest(path) == sha:
            continue
        if not download:
            raise ValueError(
                f"Missing or invalid {path}. Run 'cuebloom setup {pack}' for a free download."
            )
        print(f"Downloading {path.name} ...", flush=True)
        folder.mkdir(parents=True, exist_ok=True)
        # Verify before replacing a file, including on interrupted or concurrent setup.
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            pending = Path(temp) / path.name
            try:
                with urlopen(url, timeout=60) as response, pending.open("wb") as out:
                    shutil.copyfileobj(response, out, length=1 << 20)
            except (OSError, HTTPException) as exc:
                raise RuntimeError(
                    f"Could not download {url}: {exc}. Retry 'cuebloom setup {pack}'."
                ) from exc
            if digest(pending) != sha:
                raise ValueError(f"SHA-256 mismatch for {url}. Retry 'cuebloom setup {pack}'.")
            pending.replace(path)
    return folder
