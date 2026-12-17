"""Command-line interface for rendering and reviewing a CueBloom project."""

from __future__ import annotations

import argparse
import asyncio
import importlib.metadata
import importlib.util
import shutil
import sys
from pathlib import Path

import yaml

from . import __version__
from .acestep import executable
from .cutout import prepare_avatar
from .media import run, write_wav
from .models import PACKS, VOICES, ensure_models
from .spec import Avatar, Headline, Music, Voice, load
from .speech import WORD_LIST, edge_module, provider_for, speak

EXAMPLE = Path(__file__).parent / "examples" / "sprig"


def parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(
        prog="cuebloom", description="Create narrated portrait films from YAML."
    )
    cli.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    actions = cli.add_subparsers(dest="command", required=True)
    actions.add_parser(
        "skill",
        help="Print the bundled agent skill as Markdown.",
        description="Print the agent skill to stdout. Redirect it to your agent's cuebloom/SKILL.md.",
    )

    new = actions.add_parser("init", help="Copy the complete Sprig example into a new directory.")
    new.add_argument("directory", type=Path, help="New project folder")
    new.add_argument(
        "--template",
        choices=["launch", "shorts"],
        default="launch",
        help="launch = 1080x1350 (default), shorts = 1080x1920",
    )

    actions.add_parser(
        "doctor",
        help="Check FFmpeg, fonts, local model files and installed extras.",
        description="Verify media tools, fonts and audio model checksums without downloading.",
    )
    setup = actions.add_parser("setup", help="Download and verify free local audio models.")
    setup.add_argument("pack", choices=PACKS, help="Model files to install or repair")
    voices = actions.add_parser("voices", help="List local and optional online voices.")
    voices.add_argument(
        "--online", action="store_true", help="Query the current Edge voice directory"
    )
    voices.add_argument(
        "--locale", default="en-US", help="Locale prefix for --online, e.g. en or hi-IN"
    )

    audition = actions.add_parser("audition", help="Listen to one line and save its word events.")
    audition.add_argument("text", help="Plain text. Use punctuation for pauses.")
    audition.add_argument(
        "--voice", default=Voice().name, help="Kokoro or Edge voice ID (default: af_heart)"
    )
    audition.add_argument("--rate", default=Voice().rate, help="Use --rate=+8%%")
    audition.add_argument("--pitch", default=Voice().pitch, help="Pitch adjustment (Edge only)")
    audition.add_argument(
        "-o", "--output", default=Path("audition.wav"), type=Path, help="WAV output"
    )

    matte = actions.add_parser(
        "cutout", help="Export a full-size RGBA avatar, changing only alpha."
    )
    matte.add_argument(
        "source", type=Path, help="Original image, including any existing transparency"
    )
    matte.add_argument("-o", "--output", type=Path, required=True, help="Destination PNG")
    matte.add_argument(
        "--method",
        default="auto",
        choices=["auto", "alpha", "border", "birefnet-general"],
        help="Auto uses existing alpha, then BiRefNet if installed, then a uniform-border matte",
    )

    render = actions.add_parser("render", help="Synthesize speech, mix, animate and encode an MP4.")
    render.add_argument("project", type=Path, help="Project directory, YAML or JSON file")
    render.add_argument(
        "-o", "--output", type=Path, help="Default: build/<name>.mp4 beside project"
    )
    render.add_argument("--voice", help="Override voice and provider, e.g. af_heart")
    previews = render.add_mutually_exclusive_group()
    previews.add_argument(
        "--frames", action="store_true", help="Retain every intermediate PNG (large)"
    )
    previews.add_argument(
        "--stills", action="store_true", help="Only render scene and tap previews"
    )
    render.add_argument(
        "--music",
        choices=["procedural", "acestep", "off", "musicgen"],
        help="Override soundtrack source (legacy musicgen uses procedural)",
    )

    qa = actions.add_parser(
        "qa", help="Decode a movie, check its timeline and produce a QA report."
    )
    qa.add_argument("movie", type=Path, help="MP4 with adjacent .cuebloom render data")
    qa.add_argument("--spec", type=Path, help="Also compare to the current YAML or JSON project")
    qa.add_argument(
        "--media-only", action="store_true", help="Only check media. Works on external files."
    )
    qa.add_argument(
        "--transcript", type=Path, help="Plain-text independent transcription of the final audio"
    )
    qa.add_argument("--listening-score", type=float, help="Reviewer's score from 0 to 10")
    qa.add_argument(
        "--release", action="store_true", help="Require independent transcript and listening score"
    )
    return cli


def doctor() -> int:
    problems = []
    print(f"CueBloom {__version__} · Python {sys.version.split()[0]}")
    for binary in ("ffmpeg", "ffprobe"):
        path = shutil.which(binary)
        print(f"{binary}: {path or 'MISSING'}")
        if not path:
            problems.append(binary)
    if shutil.which("ffmpeg"):
        for flag, required in (
            (
                "-filters",
                (
                    "loudnorm",
                    "sidechaincompress",
                    "blackdetect",
                    "freezedetect",
                    "aresample",
                    "aloop",
                ),
            ),
            ("-encoders", ("libx264", "aac")),
        ):
            info = run(["ffmpeg", "-hide_banner", flag]).stdout.decode().split()
            problems.extend(name for name in required if name not in info)
    for filename in ("Caveat.ttf", "DMSans.ttf", "DejaVuSans-Bold.ttf"):
        if not (Path(__file__).parent / "fonts" / filename).exists():
            problems.append(filename)
    if not importlib.util.find_spec("onnxruntime"):
        problems.append("onnxruntime")
    for pack in PACKS:
        try:
            print(f"{pack}: {ensure_models(pack)} · verified")
        except (OSError, ValueError) as exc:
            # Recorded speech and the procedural score need neither model pack.
            print(f"{pack}: {exc}")
    for optional in ("rembg", "edge_tts"):
        print(
            f"{optional} (optional): {'installed' if importlib.util.find_spec(optional) else 'absent'}"
        )
    print(f"ace-synth (optional): {executable() or 'absent'}")
    if problems:
        print("Missing requirements: " + ", ".join(problems), file=sys.stderr)
        return 1
    print("Required media tools, filters, encoders and fonts available.")
    return 0


def project_path(path: Path) -> Path:
    return (path / "project.yaml" if path.is_dir() else path).resolve()


def skill_path() -> Path:
    # In a source checkout an editable install reads the current definition.
    source = Path(__file__).resolve().parents[2] / "SKILL.md"
    if Path(__file__).parent.parent.name == "src" and source.is_file():
        return source
    for item in importlib.metadata.files("cuebloom") or ():
        if item.as_posix().endswith("share/cuebloom/SKILL.md"):
            return Path(item.locate())
    raise ValueError("Missing bundled skill. Reinstall CueBloom from the repository.")


def execute(args: argparse.Namespace) -> int:
    if args.command == "doctor":
        return doctor()
    if args.command == "setup":
        print(f"Verified {args.pack} · {ensure_models(args.pack, download=True)}")
    elif args.command == "skill":
        sys.stdout.buffer.write(skill_path().read_bytes())
    elif args.command == "init":
        if args.directory.exists():
            raise ValueError("Choose a new directory. The destination already exists.")
        shutil.copytree(EXAMPLE, args.directory)
        path = args.directory / "project.yaml"
        if args.template == "shorts":
            path.write_text(
                path.read_text(encoding="utf-8").replace("height: 1350", "height: 1920"),
                encoding="utf-8",
            )
        print(path)
    elif args.command == "voices":
        for name in VOICES:
            default = " · default +8%" if name == Voice().name else ""
            print(f"kokoro   {name:17} US English · offline{default}")
        print("edge     en-US-AvaNeural   Optional · online")
        print("edge     en-US-AriaNeural  Optional · online")
        print("recorded Local audio and WordBoundary JSON · offline")
        if args.online:
            try:
                entries = asyncio.run(edge_module().list_voices())
            except Exception as exc:
                raise RuntimeError(f"Cannot fetch online voice catalog: {exc}") from exc
            for entry in entries:
                if entry["Locale"].startswith(args.locale):
                    print(entry["ShortName"], entry["Gender"])
    elif args.command == "audition":
        if args.output.suffix.lower() != ".wav":
            raise ValueError("Audition output must be a WAV")
        voice = Voice(name=args.voice, rate=args.rate, pitch=args.pitch)
        line = Headline(kind="headline", title="Audition", say=args.text)
        root = args.output.parent
        samples, words = speak(provider_for(voice, root, root / ".cuebloom-cache"), line, voice)
        write_wav(args.output, samples)
        args.output.with_suffix(".json").write_bytes(WORD_LIST.dump_json(words, indent=2))
        print(args.output)
    elif args.command == "cutout":
        if args.output.suffix.lower() != ".png" or args.source.resolve() == args.output.resolve():
            raise ValueError("Choose a separate output PNG")
        prepare_avatar(Path.cwd(), Avatar(image=str(args.source), method=args.method), args.output)
        print(args.output)
    elif args.command == "render":
        from .render import render

        spec = project_path(args.project)
        project = load(spec)
        if args.voice:
            settings = project.voice.model_dump(exclude={"name", "provider"})
            if args.voice in VOICES:
                pitch = settings.pop("pitch")
                volume = settings.pop("volume")
                if pitch != "+0Hz" or volume != "+0%":
                    print("Using neutral pitch and volume for Kokoro.", file=sys.stderr)
            project.voice = Voice(name=args.voice, **settings)
        if args.music:
            project.music = Music.model_validate(
                project.music.model_dump(exclude_unset=True) | {"source": args.music}
            )
        output = args.output or spec.parent / "build" / (project.name + ".mp4")
        print(render(project, spec.parent, output.resolve(), args.frames, args.stills))
    elif args.command == "qa":
        from .qa import review

        if args.media_only and (
            args.release or args.transcript or args.listening_score is not None
        ):
            raise ValueError("Listening and transcript checks need full timeline data")
        spec = load(project_path(args.spec)) if args.spec else None
        passed = review(
            args.movie.resolve(),
            spec,
            args.media_only,
            args.transcript,
            args.listening_score,
            args.release,
        )
        return 0 if passed else 1
    return 0


def main() -> int:
    args = parser().parse_args()
    try:
        return execute(args)
    except (OSError, ValueError, RuntimeError, yaml.YAMLError) as exc:
        print(f"cuebloom: {exc}", file=sys.stderr)
        return 2
