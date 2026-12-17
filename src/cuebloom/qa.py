"""Read the encoded file as well as the retained, hash-bound render evidence."""

from __future__ import annotations

import json
import math
import re
from dataclasses import asdict, dataclass
from fractions import Fraction
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from .audio import target, voice_margin
from .captions import check_words, group, tokens
from .cutout import face_metrics, read_image
from .graphics import DISPLAY, Box, font
from .media import RATE, decode, digest, ffmpeg, measure, probe
from .spec import Project, Quality
from .timeline import Timeline


@dataclass
class Check:
    name: str
    status: str
    detail: str


class Report:
    def __init__(self):
        self.checks: list[Check] = []

    def check(self, name: str, passed: bool, detail: str) -> None:
        self.checks.append(Check(name, "PASS" if passed else "FAIL", detail))

    def pending(self, name: str, required: bool, detail: str) -> None:
        self.checks.append(Check(name, "FAIL" if required else "PENDING", detail))

    @property
    def passed(self) -> bool:
        return not any(check.status == "FAIL" for check in self.checks)

    def write(self, movie: Path, mode: str) -> None:
        result = "PASS" if self.passed else "FAIL"
        if self.passed and any(check.status == "PENDING" for check in self.checks):
            result += " (listening review pending)"
        title = f"CueBloom · {movie.name} · {mode} QA · {result}"
        lines = [f"{c.status}  {c.name} — {c.detail}" for c in self.checks]
        print("\n".join([title, *lines]))
        markdown = f"# {title}\n\n" + "\n".join(f"- {line}" for line in lines) + "\n"
        movie.with_suffix(".qa.md").write_text(markdown, encoding="utf-8")
        data = {
            "movie": movie.name,
            "mode": mode,
            "passed": self.passed,
            "checks": [asdict(check) for check in self.checks],
        }
        movie.with_suffix(".qa.json").write_text(json.dumps(data, indent=2), encoding="utf-8")


def intersects(a: Box, b: Box) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def layout_checks(report: Report, data: Path, movie: Timeline) -> None:
    project = movie.project
    h, fps = project.video.design_height, project.video.fps
    expected = np.full(movie.frames, -1, dtype=int)
    taps = []
    for cue in movie.lines:
        if project.captions.enabled:
            boundaries = [math.ceil(fps * (cue.start + word.start) - 1e-8) for word in cue.words]
            boundaries.append(math.ceil(fps * cue.end - 1e-8))
            for i in range(len(cue.words)):
                expected[boundaries[i] : boundaries[i + 1]] = i
        taps.extend(
            (math.ceil((cue.start + at) * fps - 1e-8), f"tap_{i}") for i, at in enumerate(cue.taps)
        )
    minimum = 1080
    overlaps, missing, pressed = [], [], set()
    count = 0
    with (data / "layout.jsonl").open(encoding="utf-8") as records:
        for number, row in enumerate(records):
            record = json.loads(row)
            boxes = record["boxes"]
            if number != record["frame"] or number >= movie.frames or not boxes:
                raise ValueError(f"Invalid layout sequence at frame {number}")
            count += 1
            target_word = int(expected[number])
            if ("caption" in boxes) != (target_word >= 0) or record.get("word") != (
                target_word if target_word >= 0 else None
            ):
                missing.append(number)
            for key, box in boxes.items():
                x1, y1, x2, y2 = box
                if x1 >= x2 or y1 >= y2:
                    raise ValueError(f"Invalid {key} bounds at frame {number}")
                minimum = min(minimum, x1, y1, 1080 - x2, h - y2)
                if key != "caption" and "caption" in boxes and intersects(boxes["caption"], box):
                    overlaps.append((number, key))
                if key.startswith("tap_") and "card" in boxes:
                    card = boxes["card"]
                    if card[0] <= x1 < x2 <= card[2] and card[1] <= y1 < y2 <= card[3]:
                        pressed.add((number, key))
    report.check("Frame coverage", count == movie.frames, f"{count}/{movie.frames} layout records")
    report.check(
        "Safe margins",
        minimum >= project.qa.margin,
        f"minimum {minimum}px on design canvas, required {project.qa.margin}px",
    )
    report.check(
        "Caption bounds",
        not overlaps,
        f"First intersections {overlaps[:3]}" if overlaps else "0 intersections",
    )
    report.check(
        "Caption continuity",
        not missing,
        f"First missing or mistimed frames {missing[:3]}"
        if missing
        else "0 missing or mistimed frames",
    )
    seen = sum(tap in pressed for tap in taps)
    report.check("Tap targets", seen == len(taps), f"{seen}/{len(taps)} visible at the cue")


def script_checks(report: Report, timeline: Timeline) -> None:
    project = timeline.project
    total = 0
    cursor = project.voice.lead
    for scene, cue in zip(project.scenes, timeline.lines, strict=True):
        check_words(scene.script, cue.words, cue.duration)
        if abs(cue.start - cursor) > 1 / RATE:
            raise ValueError(f"Unexpected narration gap at {cue.start:.3f}s")
        cursor = cue.end + (project.voice.gap if scene.gap is None else scene.gap)
        if group(scene, cue.words, cue.duration, project.captions) != cue.chunks:
            raise ValueError(f"Caption timing mismatch at {cue.start:.3f}s")
        total += len(cue.words)
    report.check(
        "Script and word boundaries",
        True,
        f"{total} word events across {len(timeline.lines)} lines",
    )


def review_checks(
    report: Report, project: Project, transcript: Path | None, score: float | None, release: bool
) -> None:
    if transcript is None:
        report.pending(
            "Independent transcript", release, "Provide --transcript from the final audio"
        )
    else:
        heard = transcript.read_text(encoding="utf-8")
        expected = tokens(" ".join(s.script for s in project.scenes))
        for scene in project.scenes:
            if scene.code and "{code}" in scene.say:
                heard = re.sub(
                    rf"\b{re.escape(scene.code)}\b", " ".join(scene.code), heard, flags=re.I
                )
        actual = tokens(heard)
        first = next(
            (
                n
                for n, pair in enumerate(zip(expected, actual, strict=False), 1)
                if pair[0] != pair[1]
            ),
            min(len(expected), len(actual)) + 1,
        )
        detail = (
            f"{len(expected)} words matched" if actual == expected else f"Mismatch at word {first}"
        )
        report.check("Independent transcript", actual == expected, detail)
    if score is None:
        report.pending(
            "Listening", release, "Review the decoded mix, then provide --listening-score"
        )
    else:
        report.check(
            "Listening",
            project.qa.listening <= score <= 10,
            f"Reviewer supplied {score:g}/10, required {project.qa.listening:g}/10",
        )


def stem_checks(report: Report, path: Path, data: Path, timeline: Timeline) -> None:
    voice = decode(data / "voice.wav")
    music = decode(data / "music.wav", 2)
    if len(voice) != timeline.samples or len(music) != timeline.samples:
        raise ValueError("Retained stems have inconsistent durations")
    final = decode(path)
    n = min(len(final), len(voice))
    # At zero lag the AAC downmix should strongly correlate with the voice.
    dot = np.dot(final[:n], voice[:n])
    norm = np.linalg.norm(final[:n]) * np.linalg.norm(voice[:n])
    correlation = float(dot / max(norm, 1e-9))
    report.check("Narration sync", correlation >= 0.45, f"zero-lag correlation {correlation:.3f}")
    if timeline.project.music.source != "off":
        separation = voice_margin(voice, music)
        limit = timeline.project.qa.voice_margin_db
        worst = separation
        for cue in timeline.lines:
            line = slice(round(RATE * cue.start), round(RATE * cue.end))
            worst = min(worst, voice_margin(voice[line], music[line]))
        report.check(
            "Voice over music",
            worst >= limit and np.any(music),
            f"{separation:.2f} dB in voiced windows, minimum {worst:.2f} dB, required {limit:g} dB",
        )
    avatar = timeline.project.avatar
    if avatar:
        diff, coverage = face_metrics(
            read_image(data / "source.png"), read_image(data / "avatar.png"), avatar.face
        )
        passed = diff <= timeline.project.qa.face_diff and (
            coverage >= 0.95 if avatar.face else coverage > 0
        )
        area = "face" if avatar.face else "full source"
        report.check(
            "Avatar fidelity",
            passed,
            f"{area} maximum RGB delta {diff}/255, {coverage:.1%} opaque before scale",
        )


def faststart(path: Path) -> bool:
    """Inspect MP4 atom order without loading the video payload."""
    with path.open("rb") as file:
        while len(header := file.read(8)) == 8:
            size, kind = int.from_bytes(header[:4], "big"), header[4:]
            if kind == b"moov":
                return True
            if kind == b"mdat":
                return False
            if size == 1:
                size = int.from_bytes(file.read(8), "big") - 8
            if size < 8:
                break
            file.seek(size - 8, 1)
    return False


def sample_indices(movie: Timeline | None, duration: float, fps: float) -> list[int]:
    last = max(0, round(duration * fps) - 1)
    if movie:
        times = []
        for line in movie.lines:
            times.append(line.start + line.duration * 0.62)
            times.extend(line.start + tap + 0.07 for tap in line.taps)
        return sorted({min(last, round(t * fps)) for t in times} | {last})
    return sorted(set(np.linspace(0, last, 12, dtype=int).tolist()))


def scan_frames(
    report: Report,
    path: Path,
    qa: Quality,
    movie: Timeline | None,
    duration: float,
    fps: float,
    aspect: float,
) -> None:
    frames = sample_indices(movie, duration, fps)
    width, height = 270, round(270 * aspect)
    select = "+".join(f"eq(n,{n})" for n in frames)
    filters = (
        f"blackdetect=d=0:pix_th=0.06:pic_th=0.985,blackframe=amount=99:threshold=24,"
        f"freezedetect=n=-60dB:d={qa.freeze_seconds},select='{select}',scale={width}:{height}"
    )
    raw = ffmpeg(
        "-i",
        path,
        "-an",
        "-vf",
        filters,
        "-vsync",
        "0",
        "-pix_fmt",
        "rgb24",
        "-f",
        "rawvideo",
        "-",
        log="info",
    )
    log = raw.stderr.decode(errors="replace")
    black = re.findall(r"black_start:([\d.]+)", log)
    dark = re.findall(r"pblack:\s*(\d+)", log)
    frozen = re.findall(r"freeze_start:\s*([\d.]+)", log)
    report.check(
        "Black frames", not (black or dark), f"{len(black)} black runs, {len(dark)} dark frames"
    )
    freeze_detail = f"{len(frozen)} events at {qa.freeze_seconds:g}s threshold"
    if frozen:
        freeze_detail += f", starting at {', '.join(frozen[:4])}s"
    report.check("Frozen frames", not frozen, freeze_detail)
    count = width * height * 3
    tiles = len(raw.stdout) // count
    report.check("Frame extraction", tiles == len(frames), f"{tiles}/{len(frames)} decoded samples")
    if not tiles:
        return
    cols = min(4, tiles)
    sheet = Image.new(
        "RGB", ((width + 12) * cols + 12, (height + 45) * math.ceil(tiles / cols) + 12), "#101A21"
    )
    pen = ImageDraw.Draw(sheet)
    for i in range(tiles):
        frame = Image.frombytes("RGB", (width, height), raw.stdout[count * i : count * (i + 1)])
        x, y = 12 + (i % cols) * (width + 12), 12 + (i // cols) * (height + 45)
        sheet.paste(frame, (x, y))
        pen.text(
            (x, y + height + 5),
            f"{frames[i] / fps:05.2f} s   /   {frames[i]:04d}",
            fill="#DBF88F",
            font=font(DISPLAY, 17, 650),
        )
    sheet.save(path.with_suffix(".sheet.jpg"), quality=94, subsampling=0)


def media_checks(report: Report, path: Path, project: Project, movie: Timeline | None) -> None:
    info = probe(path)
    streams = {item["codec_type"]: item for item in info["streams"]}
    if "video" not in streams:
        raise ValueError("Missing video stream")
    video = streams["video"]
    fps = float(Fraction(video["avg_frame_rate"]))
    duration = float(video.get("duration", info["format"]["duration"]))
    width, height = video["width"], video["height"]
    spec = project.video
    report.check(
        "Resolution and rate",
        (width, height) == (spec.width, spec.height) and abs(fps - spec.fps) < 0.01,
        f"{width}×{height}, {fps:g} fps",
    )
    report.check(
        "Video codec",
        video["codec_name"] == "h264" and video["pix_fmt"] == "yuv420p",
        f"{video['codec_name']} {video['pix_fmt']}",
    )
    report.check("Fast start", faststart(path), "MP4 moov atom must precede mdat")
    length_ok = duration > 0
    if movie:
        length_ok &= (
            abs(duration - movie.duration) <= 0.5 / spec.fps
            and int(video.get("nb_frames", -1)) == movie.frames
        )
    report.check("Duration", length_ok, f"{duration:.3f}s, {video.get('nb_frames', '?')} frames")
    scan_frames(report, path, project.qa, movie, duration, fps, height / width)
    audio = streams.get("audio")
    if not audio:
        report.check("Audio", False, "Missing audio stream")
        return
    report.check(
        "Audio format",
        audio["codec_name"] == "aac"
        and audio.get("profile") == "LC"
        and int(audio["sample_rate"]) == RATE
        and audio["channels"] == 2,
        f"{audio['codec_name']} {audio.get('profile', '')}, {audio['sample_rate']} Hz, {audio['channels']} ch",
    )
    skew = abs(float(audio.get("duration", 0)) - duration)
    start = abs(float(audio.get("start_time", 0)) - float(video.get("start_time", 0)))
    report.check(
        "Stream sync",
        max(skew, start) <= max(0.05, 1 / fps),
        f"start Δ {start:.3f}s, duration Δ {skew:.3f}s",
    )
    stats = measure(path, target(project.qa))
    lufs, peak = stats["input_i"], stats["input_tp"]
    report.check(
        "Integrated loudness",
        abs(lufs - project.qa.lufs) <= project.qa.tolerance,
        f"{lufs:.2f} LUFS, target {project.qa.lufs:g} ± {project.qa.tolerance:g}",
    )
    report.check(
        "True peak",
        math.isfinite(peak) and peak <= project.qa.peak,
        f"{peak:.2f} dBTP, ceiling {project.qa.peak:g}",
    )


def project_matches(spec: Project, saved: Project) -> bool:
    # Older timelines contain the previous defaults even for providers that
    # never used them. Always compare the selected providers themselves.
    ignored = {}
    if spec.music.source in {"procedural", "file", "off"}:
        ignored["music"] = {"prompt"}
    if spec.voice.provider == "recorded":
        ignored["voice"] = {"name"}
    return spec.model_dump(exclude=ignored) == saved.model_dump(exclude=ignored)


def review(
    path: Path,
    spec: Project | None = None,
    media_only: bool = False,
    transcript: Path | None = None,
    score: float | None = None,
    release: bool = False,
) -> bool:
    if not path.is_file():
        raise ValueError(f"Movie not found: {path}")
    report = Report()
    mode = "media" if media_only else "release" if release else "automatic"
    data = path.with_suffix(".cuebloom")
    try:
        if media_only:
            settings = spec or Project.model_construct()
            media_checks(report, path, settings, None)
        else:
            if not (data / ".generated").is_file():
                raise ValueError(
                    "Missing .cuebloom render data. Use --media-only for external files."
                )
            manifest = json.loads((data / ".generated").read_text(encoding="utf-8"))
            hashes = {
                p.name: digest(p) for p in data.iterdir() if p.is_file() and p.name != ".generated"
            }
            report.check(
                "Render provenance",
                digest(path) == manifest["movie"] and hashes == manifest["files"],
                "Encoded MP4 and retained stage checksums",
            )
            movie = Timeline.read(data / "timeline.json")
            if spec:
                report.check(
                    "Project match",
                    project_matches(spec, movie.project),
                    "Supplied project against timeline settings",
                )
            media_checks(report, path, movie.project, movie)
            script_checks(report, movie)
            layout_checks(report, data, movie)
            stem_checks(report, path, data, movie)
            review_checks(report, movie.project, transcript, score, release)
    except (
        ValueError,
        RuntimeError,
        OSError,
        KeyError,
        IndexError,
        TypeError,
        ZeroDivisionError,
    ) as exc:
        report.check("Review inputs", False, str(exc))
    report.write(path, mode)
    return report.passed
