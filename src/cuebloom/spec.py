"""The public storyboard schema, shared by init, render and QA."""

from __future__ import annotations

import warnings
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, PositiveFloat, ValidationInfo, model_validator

from .easing import Curve
from .models import VOICES

Color = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]
Text = Annotated[str, Field(min_length=1, max_length=500)]
Seconds = Annotated[float, Field(ge=0, le=120)]
Position = tuple[int, int]
Rect = tuple[int, int, int, int]  # left, top, width, height
PROMPT = (
    "Upbeat electronic pop instrumental for a product walkthrough, soft steady drums, "
    "warm bass, bright plucked synths and gentle chords. Sparse arrangement with "
    "space for narration, no vocals."
)


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)


class Video(Model):
    width: int = Field(1080, ge=270, le=4320, multiple_of=2)
    height: int = Field(1350, ge=338, le=7680, multiple_of=2)
    fps: int = Field(30, ge=12, le=60)
    crf: int = Field(17, ge=0, le=40)
    preset: Literal[
        "ultrafast",
        "superfast",
        "veryfast",
        "faster",
        "fast",
        "medium",
        "slow",
        "slower",
        "veryslow",
    ] = "medium"
    aac_kbps: int = Field(192, ge=96, le=320)

    @property
    def design_height(self) -> int:
        return round(1080 * self.height / self.width)

    @model_validator(mode="after")
    def portrait(self) -> Video:
        if not 1350 <= self.design_height <= 1920:
            raise ValueError("Use a portrait aspect ratio between 4:5 and 9:16")
        return self


class Voice(Model):
    provider: Literal["kokoro", "edge", "recorded"] = "kokoro"
    name: Text = "af_heart"
    rate: str = Field("+8%", pattern=r"^[+-]\d+%$")
    pitch: str = Field("+0Hz", pattern=r"^[+-]\d+Hz$")
    volume: str = Field("+0%", pattern=r"^[+-]\d+%$")
    fade_ms: int = Field(30, ge=0, le=100)
    lufs: float = Field(-16, ge=-30, le=-10)
    peak: float = Field(-2.0, ge=-9, le=0)
    lra: float = Field(11, ge=1, le=50)
    gap: Seconds = 0.35
    lead: Seconds = 0.28
    tail: Seconds = 1.6

    @model_validator(mode="after")
    def settings(self) -> Voice:
        # Original storyboards often specified only a Microsoft voice ID.
        if "provider" not in self.model_fields_set and (
            self.name.endswith("Neural")
            or self.name.startswith("Microsoft Server Speech Text to Speech Voice (")
        ):
            self.provider = "edge"
        if self.provider == "edge" and "name" not in self.model_fields_set:
            self.name = "en-US-AvaNeural"
        if self.provider == "edge" and self.name in VOICES:
            raise ValueError(f"Use provider: kokoro for the local voice {self.name}")
        if self.provider == "kokoro":
            if self.name not in VOICES:
                raise ValueError(f"Choose a Kokoro voice from {', '.join(VOICES)}")
            if not -50 <= int(self.rate[:-1]) <= 100:
                raise ValueError("Kokoro rate must be between -50% and +100%")
            if int(self.pitch[:-2]) or int(self.volume[:-1]):
                raise ValueError("Kokoro supports rate only. Use pitch +0Hz and volume +0%.")
        return self


class Duck(Model):
    threshold: float = Field(0.02, ge=0.001, le=1)
    ratio: float = Field(8, ge=1, le=20)
    attack: float = Field(20, ge=0.01, le=2000)
    release: float = Field(350, ge=0.01, le=9000)
    mix: float = Field(0.9, ge=0, le=1)
    makeup: float = Field(1, ge=1, le=64)


class Music(Model):
    source: Literal["procedural", "file", "acestep", "musicgen", "off"] = "procedural"
    file: Text | None = None
    bpm: float = Field(130, ge=60, le=200)
    level_db: float = Field(-21.5, ge=-60, le=-6)
    effects_db: float = Field(-2.0, ge=-60, le=6)
    percussion: bool = True
    crossfade: float = Field(2, ge=0, le=15)
    prompt: Text = PROMPT
    # Accepted for compatibility with version 1 MusicGen projects and timelines.
    tokens: int = Field(300, ge=100, le=1500)
    guidance: float = Field(3, ge=1, le=10)
    temperature: float = Field(1, gt=0, le=2)
    top_k: int = Field(250, ge=1, le=2048)
    duck: Duck = Duck()

    @model_validator(mode="after")
    def settings(self, info: ValidationInfo) -> Music:
        if self.source == "file" and not self.file:
            raise ValueError("music.source=file needs music.file")
        # Only new renders get the fallback. QA must see what the movie used.
        if self.source == "musicgen" and not (info.context or {}).get("saved_timeline"):
            warnings.warn(
                "MusicGen has been retired. It defaults to procedural music. "
                "Choose 'acestep' for prompts.",
                stacklevel=2,
            )
            self.source = "procedural"
        if self.source == "acestep" and "percussion" not in self.model_fields_set:
            self.percussion = False
            # A subsequent --music override should keep only explicit choices.
            self.model_fields_set.discard("percussion")
        return self


class Captions(Model):
    enabled: bool = True
    max_words: int = Field(2, ge=1, le=6)
    size: int = Field(74, ge=36, le=100)
    stroke: int = Field(6, ge=0, le=12)
    active_scale: float = Field(1.06, ge=1, le=1.2)
    color: Color = "#FFFFFF"
    active: Color = "#FFC93C"
    bottom: int = Field(110, ge=40, le=200)
    font: Text | None = None


class Avatar(Model):
    image: Text
    method: Literal["auto", "alpha", "border", "birefnet-general"] = "auto"
    face: Rect | None = None


class Phone(Model):
    card: Rect = (220, 110, 640, 1180)
    screen: Rect = (232, 118, 616, 1164)
    radius: int = Field(54, ge=12, le=100)
    layout: Literal["fit", "window"] = "fit"

    @model_validator(mode="after")
    def geometry(self) -> Phone:
        x, y, w, h = self.card
        a, b, u, v = self.screen
        if not (x >= 0 and y >= 0 and w > 240 and h > 400 and x + w <= 1080):
            raise ValueError("Invalid phone card bounds")
        if not (x <= a < a + u <= x + w and y <= b < b + v <= y + h and u >= 200 and v >= 350):
            raise ValueError("Screen must fit inside the card")
        return self


class Theme(Model):
    background: Color = "#0B1026"
    backdrop: Text | None = None
    accent: Color = "#FFC93C"
    orbs: tuple[Color, Color, Color] = ("#FF9933", "#FFFFFF", "#138808")
    particles: int = Field(64, ge=0, le=500)
    confetti: int = Field(280, ge=0, le=2000)


class Quality(Model):
    lufs: float = Field(-14, ge=-30, le=-10)
    peak: float = Field(-1.5, ge=-9, le=0)
    lra: float = Field(11, ge=1, le=50)
    tolerance: float = Field(0.5, gt=0, le=3)
    voice_margin_db: float = Field(12, ge=0, le=50)
    margin: int = Field(40, ge=0, le=100)
    face_diff: int = Field(2, ge=0, le=255)
    listening: float = Field(7, ge=0, le=10)
    freeze_seconds: PositiveFloat = 0.75


class Motion(Model):
    enter: Curve = "ease_out_back"
    camera: Curve = "ease_in_out_cubic"
    guide: Curve = "ease_in_out_cubic"
    enter_seconds: PositiveFloat = 0.55
    guide_seconds: PositiveFloat = 0.75
    transition_seconds: PositiveFloat = 0.38


class Keyframe(Model):
    at: Seconds
    center: Position
    zoom: float = Field(1, ge=1, le=5)


class Tap(Model):
    at: Seconds | Text
    point: Position
    radius: int = Field(48, ge=20, le=120)


class Scene(Model):
    say: Text
    title: Text
    eyebrow: Text | None = None
    gap: Seconds | None = None
    chunks: list[Annotated[int, Field(ge=1, le=6)]] | None = None
    transition: Literal["fade", "slide", "cut"] = "fade"
    curve: Curve | None = None
    take: Text | None = None
    code: str | None = Field(None, pattern=r"^[A-Za-z0-9]{1,32}$")

    @model_validator(mode="after")
    def valid_line(self) -> Scene:
        if "{code}" in self.say and not self.code:
            raise ValueError("Supply code for the {code} placeholder")
        if any(mark in self.say for mark in "<>"):
            raise ValueError("Use plain speech with punctuation, without SSML")
        return self

    @property
    def script(self) -> str:
        return self.say.replace("{code}", " ".join(self.code or ""))


class Guide(Scene):
    kind: Literal["guide"]


class Headline(Scene):
    kind: Literal["headline"]
    art: Text | None = None


class Walkthrough(Scene):
    kind: Literal["phone"]
    image: Text
    step: int = Field(ge=1, le=99)
    camera: list[Keyframe] = Field(default_factory=list)
    taps: list[Tap] = Field(default_factory=list)
    guide: bool = True

    @model_validator(mode="after")
    def ordered(self) -> Walkthrough:
        times = [key.at for key in self.camera]
        if sorted(set(times)) != times:
            raise ValueError("Camera times must strictly increase")
        return self


class Celebration(Scene):
    kind: Literal["celebrate"]
    amount: int = Field(gt=0, le=10**15)
    at: Seconds | Text = 0.2
    count_seconds: PositiveFloat = 1.25


class Signature(Scene):
    kind: Literal["signature"]
    signature: Text


Shot = Annotated[
    Guide | Headline | Walkthrough | Celebration | Signature, Field(discriminator="kind")
]


class Project(Model):
    version: Literal[1] = 1
    name: str = Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}$")
    video: Video = Video()
    voice: Voice = Voice()
    music: Music = Music()
    captions: Captions = Captions()
    avatar: Avatar | None = None
    phone: Phone = Phone()
    theme: Theme = Theme()
    motion: Motion = Motion()
    qa: Quality = Quality()
    seed: int = Field(11, ge=0)
    scenes: list[Shot] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def dependencies(self) -> Project:
        for n, scene in enumerate(self.scenes, 1):
            if isinstance(scene, Guide) and not self.avatar:
                raise ValueError(f"Scene {n}: a guide needs project.avatar")
            if self.voice.provider == "recorded" and not scene.take:
                raise ValueError(f"Scene {n}: recorded narration needs a take")
        return self


def load(path: Path) -> Project:
    return Project.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
