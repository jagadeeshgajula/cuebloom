"""US English Kokoro with Misaki pronunciations and model-predicted word timings."""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Iterator

import numpy as np

from .captions import WORD_PATTERN, Word
from .models import ensure_models
from .spec import Scene

DIGITS = "zero one two three four five six seven eight nine".split()
SAMPLE_RATE = 24_000
FRAME_SAMPLES = 600


def append_s(phones: str) -> str:
    """Inflect a spoken word or letter name for a plural or possessive."""
    if phones[-1] in "szʃʒʧʤ":
        return phones + "ᵻz"
    return phones + ("s" if phones[-1] in "ptkfθ" else "z")


class Synthesizer:
    def __init__(self, name: str):
        import onnxruntime as ort

        folder = ensure_models("kokoro")
        options = ort.SessionOptions()
        # A large thread pool costs more than it saves on short CPU utterances.
        options.intra_op_num_threads = 2
        self.model = ort.InferenceSession(
            str(folder / "model_quantized.onnx"), options, providers=["CPUExecutionProvider"]
        )
        self.g2p = ort.InferenceSession(
            str(folder / "misaki-en_us-g2p.onnx"), options, providers=["CPUExecutionProvider"]
        )
        self.data = json.loads((folder / "misaki-en_us-g2p.json").read_bytes())
        self.graphemes = {c: i for i, c in enumerate(self.data["graphemes"])}
        self.styles = np.fromfile(folder / f"{name}.bin", dtype="<f4").reshape(-1, 256)

    def predict(self, word: str) -> str:
        """Autoregressive Misaki fallback for words outside the pronunciation lists."""
        data = self.data
        letters = [self.graphemes[c] for c in word]
        # Both encoder and decoder position tables include the two special tokens.
        if len(letters) + 2 > data["max_steps"]:
            raise ValueError(f"Word {word!r} is too long for Misaki. Split it into shorter words.")
        source = np.array([[data["bos_id"], *letters, data["eos_id"]]], dtype=np.int64)
        # The decoder emits BOS before the first phoneme.
        ids = [data["start_id"], data["bos_id"]]
        for _ in range(data["max_steps"] - len(ids) + 1):
            inputs = {"input_ids": source, "decoder_input_ids": np.array([ids], dtype=np.int64)}
            logits = self.g2p.run(["logits"], inputs)[0]
            token = int(logits[0, -1].argmax())
            if token == data["eos_id"] and len(ids) > 2:
                return "".join(data["phonemes"][i] for i in ids[2:])
            if token <= data["unknown_id"]:
                break
            ids.append(token)
        raise ValueError(f"Cannot pronounce {word!r}. Spell it out or use a recorded take.")

    def letter(self, char: str) -> str:
        name = DIGITS[int(char)] if char.isdigit() else char.upper()
        return self.data["gold"][name]

    def pronounce(self, text: str) -> str:
        normalized = unicodedata.normalize("NFKD", text.replace("’", "'"))
        word = "".join(c for c in normalized if not unicodedata.combining(c))
        if not re.fullmatch("[A-Za-z0-9']+", word):
            raise ValueError(
                f"Kokoro expects US English. Spell out {text!r} or use recorded audio."
            )
        lower = word.lower()
        if lower == "a":
            return "ɐ"
        if lower == "the":
            return "ðə"
        for lexicon in (self.data["gold"], self.data["silver"]):
            phones = lexicon.get(word) or lexicon.get(lower)
            if phones:
                if isinstance(phones, str):
                    return phones
                # Keep demonstratives distinct from "the" in fast narration.
                if lower in {"this", "these", "those"} and "None" in phones:
                    return phones["None"]
                return phones["DEFAULT"]
        # Consult the lexicon first so uppercase copy like "GET IT NOW" is spoken.
        if word.isalnum() and (
            any(c.isdigit() for c in word) or (word.isupper() and 1 < len(word) <= 3)
        ):
            return " ".join(self.letter(c) for c in word)
        stem = lower[:-1].removesuffix("'")
        if lower.endswith("'s") or (lower.endswith("s") and stem in self.data["gold"]):
            return append_s(self.pronounce(word[:-1].removesuffix("'")))
        if any(c not in self.graphemes for c in lower):
            raise ValueError(f"Spell out {text!r} in English.")
        return self.predict(lower)

    def pronunciations(self, scene: Scene) -> Iterator[tuple[str, str, str]]:
        """Keep the original caption text, its phonemes and the pause that follows it."""
        matches = list(re.finditer(r"\{code\}(?:['’][sS]\b)?|" + WORD_PATTERN, scene.say))
        if not matches:
            raise ValueError("Supply at least one spoken word")
        for index, match in enumerate(matches):
            stop = matches[index + 1].start() if index + 1 < len(matches) else len(scene.say)
            punctuation = re.search("[,.!?;:…—]", scene.say[match.end() : stop])
            pause = punctuation.group() if punctuation else ""
            if not pause and scene.say.startswith("{code}", stop):
                pause = ":"
            text = match.group()
            if text.startswith("{code}"):
                # Keep one beat per character. Scene.script attaches a possessive
                # to the final character, which still needs its letter or digit name.
                for char in scene.code[:-1]:
                    yield char, self.letter(char), ","
                last = scene.code[-1]
                suffix = text.removeprefix("{code}")
                sound = self.letter(last)
                yield last + suffix, append_s(sound) if suffix else sound, pause
            else:
                yield text, self.pronounce(text), pause

    def synthesize(self, scene: Scene, speed: float) -> tuple[np.ndarray, list[Word]]:
        clips, words = [], []
        phones, spans = "", []
        offset = 0
        for text, sound, pause in self.pronunciations(scene):
            if len(sound) + len(pause) > len(self.styles):
                raise ValueError(f"Word {text!r} exceeds Kokoro's 510-token limit")
            if len(phones) + 1 + len(sound) + len(pause) > len(self.styles) and phones:
                audio, events = self.render(phones, spans, speed, offset)
                clips.append(audio)
                words.extend(events)
                offset += len(audio)
                phones, spans = "", []
            if phones:
                phones += " "
            spans.append((text, len(phones), len(phones) + len(sound)))
            phones += sound + pause
        audio, events = self.render(phones, spans, speed, offset)
        return np.concatenate([*clips, audio]), [*words, *events]

    def render(
        self, phones: str, spans: list[tuple[str, int, int]], speed: float, offset: int
    ) -> tuple[np.ndarray, list[Word]]:
        tokens = [self.data["kokoro_vocab"][c] for c in phones]
        inputs = {
            "input_ids": np.array([[0, *tokens, 0]], dtype=np.int64),
            "style": self.styles[len(tokens) - 1 : len(tokens)],
            "speed": np.array([speed], dtype=np.float32),
        }
        waveform, durations = self.model.run(["waveform", "durations"], inputs)
        # Mirror the graph's round-and-clamp before summing. Spaces, punctuation
        # and both boundary tokens consume frames even though they aren't words.
        frames = np.maximum(1, np.rint(durations.ravel()))
        if (
            len(frames) != len(tokens) + 2
            or frames.sum() * FRAME_SAMPLES != waveform.size
            or not np.isfinite(waveform).all()
            or np.max(np.abs(waveform)) < 1e-5
        ):
            raise ValueError("Invalid Kokoro audio or phoneme durations")
        # A phoneme starts after the leading boundary and all preceding phones.
        # The decoder's acoustic onset precedes that boundary by about two frames.
        ends = np.cumsum(frames, dtype=np.int64)
        times = (offset + (ends - min(2, ends[0])) * FRAME_SAMPLES) / SAMPLE_RATE
        words = [Word(text=text, start=times[a], end=times[b]) for text, a, b in spans]
        return waveform.ravel(), words
