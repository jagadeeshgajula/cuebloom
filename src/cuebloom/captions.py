"""Map spoken words to short, punctuated, non-overlapping caption cues."""

from __future__ import annotations

import re

from pydantic import Field

from .spec import Captions, Model, Scene, Text

WORD_PATTERN = r"[^\W_]+(?:['’][^\W_]+)*"


class Word(Model):
    text: Text
    start: float = Field(ge=0)
    end: float = Field(gt=0)


class Chunk(Model):
    first: int
    stop: int
    start: float
    end: float


def tokens(text: str) -> list[str]:
    return re.findall(WORD_PATTERN, text.casefold().replace("’", "'"))


def check_words(script: str, words: list[Word], duration: float) -> None:
    received = tokens(" ".join(w.text for w in words))
    if not received or received != tokens(script):
        raise ValueError(
            f"Spoken boundaries differ from script: {received}. Spell out numbers and abbreviations."
        )
    previous = -1.0
    for word in words:
        if not (previous < word.start < duration and word.start < word.end <= duration + 0.10):
            raise ValueError(f"Invalid word timing for {word.text!r} in {duration:.3f}s of audio")
        previous = word.start


def punctuate(script: str, words: list[Word]) -> list[str]:
    """Restore punctuation when the provider returns plain lexical words."""
    matches = re.findall(r"[\w]+(?:['’][\w]+)*[.?!,;:…]*", script)
    if len(matches) == len(words):
        return [part.upper() for part in matches]
    return [w.text.upper() for w in words]


def group(scene: Scene, words: list[Word], duration: float, style: Captions) -> list[Chunk]:
    if not style.enabled:
        return []
    if scene.chunks is not None:
        sizes = scene.chunks
        if sum(sizes) != len(words) or any(size > style.max_words for size in sizes):
            raise ValueError("chunks must cover the whole line and respect captions.max_words")
    else:
        sizes = []
        count = 0
        for word in punctuate(scene.script, words):
            count += 1
            if count == style.max_words or word.endswith((".", "!", "?", ";", ",", ":", "…")):
                sizes.append(count)
                count = 0
        if count:
            sizes.append(count)
    chunks = []
    first = 0
    for size in sizes:
        stop = first + size
        # The encoder often leaves a tail after the final boundary. Hold to the
        # decoded sample count, even when the last spoken syllable is short.
        end = words[stop].start if stop < len(words) else duration
        chunks.append(Chunk(first=first, stop=stop, start=words[first].start, end=end))
        first = stop
    return chunks


def active(chunks: list[Chunk], words: list[Word], now: float) -> tuple[Chunk, int] | None:
    for chunk in chunks:
        if chunk.start <= now < chunk.end:
            index = max(i for i in range(chunk.first, chunk.stop) if words[i].start <= now)
            return chunk, index
    return None
