"""Build in isolation, stream RGB24 via stdin, then publish matching movie and QA data."""

from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path

from filelock import FileLock

from .animation import Animator
from .audio import build_audio
from .cutout import prepare_avatar, read_image
from .media import RATE, digest
from .spec import Project, Video
from .timeline import Timeline, compile_timeline


def encoder(video: Video, audio: Path, output: Path) -> list[str]:
    return [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s:v",
        f"{video.width}x{video.height}",
        "-framerate",
        str(video.fps),
        "-i",
        "pipe:0",
        "-i",
        str(audio),
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-c:v",
        "libx264",
        "-crf",
        str(video.crf),
        "-preset",
        video.preset,
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        "-c:a",
        "aac",
        "-profile:a",
        "aac_low",
        "-b:a",
        f"{video.aac_kbps}k",
        "-ar",
        str(RATE),
        "-ac",
        "2",
        str(output),
    ]


def preview(animator: Animator, output: Path) -> None:
    output.mkdir()
    movie = animator.movie
    for i, cue in enumerate(movie.lines, 1):
        times = [0.72 * cue.duration, *cue.taps]
        for j, at in enumerate(times):
            index = min(movie.frames - 1, round((cue.start + at) * movie.project.video.fps))
            frame = animator.at(index)
            frame.image.save(output / f"{i:02d}-{j:02d}.png")


def encode(animator: Animator, data: Path, output: Path, frames: bool) -> None:
    movie = animator.movie
    if frames:
        (data / "frames").mkdir()
    cmd = encoder(movie.project.video, data / "master.wav", output)
    with (
        tempfile.TemporaryFile() as log,
        (data / "layout.jsonl").open("w", encoding="utf-8") as layout,
    ):
        with subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=log) as proc:
            try:
                for n in range(movie.frames):
                    frame = animator.at(n)
                    if frames:
                        frame.image.save(data / "frames" / f"{n:06d}.png")
                    proc.stdin.write(frame.image.tobytes())
                    record = {"frame": n, "boxes": frame.boxes, "word": frame.word}
                    layout.write(json.dumps(record) + "\n")
                    if n % (movie.project.video.fps * 5) == 0:
                        print(f"  Frame {n + 1}/{movie.frames}", flush=True)
                proc.stdin.close()
            except BrokenPipeError:
                proc.wait()
            except BaseException:
                proc.terminate()
                raise
            if proc.wait():
                log.seek(0)
                raise RuntimeError(
                    f"FFmpeg encode failed: {log.read().decode(errors='replace')[-1200:]}"
                )


def publish(staging: Path, pairs: list[tuple[Path, Path]]) -> None:
    """Keep earlier renders intact if replacement of either output fails."""
    backups = []
    installed = []
    try:
        for i, (source, dest) in enumerate(pairs):
            if dest.exists():
                backup = staging / f"old-{i}"
                dest.rename(backup)
                backups.append((backup, dest))
            source.rename(dest)
            installed.append((source, dest))
    except BaseException:
        for source, dest in reversed(installed):
            dest.rename(source)
        for backup, dest in reversed(backups):
            backup.rename(dest)
        raise


def render(
    project: Project, root: Path, output: Path, frames: bool = False, stills: bool = False
) -> Path:
    if output.suffix.lower() != ".mp4" or output.is_dir():
        raise ValueError("Use an .mp4 file as output")
    cache = output.parent / ".cuebloom-cache"
    cache.mkdir(parents=True, exist_ok=True)
    lock = FileLock(cache / f"{output.name}.lock", timeout=30)
    destination = output.with_suffix(".stills" if stills else ".cuebloom")
    if destination.exists() and not (destination / ".generated").is_file():
        raise ValueError(f"Refusing to overwrite unrelated files in {destination}")
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".cuebloom-") as workspace:
        staging = Path(workspace)
        data = staging / "data"
        data.mkdir()
        if project.avatar:
            prepare_avatar(root, project.avatar, data / "avatar.png")
            read_image(root / project.avatar.image).save(data / "source.png")
        compile_timeline(project, root, data, cache)
        movie = Timeline.read(data / "timeline.json")
        animator = Animator(movie, root, data)
        if stills:
            preview(animator, staging / "stills")
            (staging / "stills" / ".generated").touch()
            with lock:
                publish(staging, [(staging / "stills", destination)])
            return destination
        build_audio(movie, root, data, cache)
        video = staging / "movie.mp4"
        encode(animator, data, video, frames)
        (data / "master.wav").unlink()
        files = {p.name: digest(p) for p in sorted(data.iterdir()) if p.is_file()}
        manifest = {"movie": digest(video), "files": files}
        (data / ".generated").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        with lock:
            publish(staging, [(data, destination), (video, output)])
            for suffix in (".qa.json", ".qa.md", ".sheet.jpg"):
                output.with_suffix(suffix).unlink(missing_ok=True)
    return output
