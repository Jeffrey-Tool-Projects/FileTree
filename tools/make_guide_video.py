"""Film the two feature videos in Traditional Chinese: ``py -3 tools/make_guide_video.py``.

The hidden window uses pages, dialogs and illustrated examples with made-up data only
(``guide_demo``, ``guide_stage``). Below ``Description/Promo/`` it writes:

- ``FileTree_Full_zh-TW.mp4`` and ``.srt``: 100 scenes in eight chapters, 10:00;
- ``FileTree_zh-TW.mp4`` and ``.srt``: 16 of those scenes, 1:36.

Every scene lasts six seconds, so the chapter links on the tutorial page keep working. Git ignores the videos; the
score comes from the previous ones or from matching AAC tracks passed via --music. Each chapter is filmed by a
process of its own, ``--jobs`` of them at a time. Needs
``py -3 -m pip install imageio-ffmpeg opencv-python``.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import traceback

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtGui import QColor  # noqa: E402

from je_file_tree.gui.chart_palette import PALETTES, STANDARD  # noqa: E402
from tools import guide_text as text  # noqa: E402
from tools.guide_film import SCENE, SECONDS, Caption, Track  # noqa: E402
from tools.guide_scenes import Guide  # noqa: E402
from tools.intro_film import FPS, Encoder  # noqa: E402
from tools.intro_stage import SCALE  # noqa: E402
from tools.output_folder import inside_repository  # noqa: E402

OUTPUT = ROOT / "Description" / "Promo"
NAMES = {"full": "FileTree_Full_zh-TW", "overview": "FileTree_zh-TW"}
_TITLES = {"full": text.FULL_TITLE, "overview": text.OVERVIEW_TITLE}
_COLOURS = [QColor(PALETTES[STANDARD][kind]) for kind in
            ("video", "programs", "archives", "images", "audio", "documents", "code", "video")]
_GAP = .08  # seconds without a subtitle at the end of a scene


def scenes_of(version: str) -> tuple[str, ...]:
    """The scenes of one version, in order."""
    return text.SCENES if version == "full" else text.OVERVIEW


def blocks(version: str) -> list[tuple[int, int, QColor]]:
    """The parts of the progress line: one per chapter, or one per scene of the overview."""
    found, start = [], 0
    for number, (_title, scenes) in enumerate(text.CHAPTERS):
        count = sum(name in scenes for name in scenes_of(version))
        steps = [count] if version == "full" else [1] * count
        for step in steps:
            found.append((start, start + step * SCENE, _COLOURS[number]))
            start += step * SCENE
    return found


def track(version: str, chapter: int, encoder: Encoder) -> Track:
    """The part of one version that chapter ``chapter`` (from 0) contributes."""
    chosen, title = scenes_of(version), text.CHAPTERS[chapter][0]
    name = f"第 {chapter + 1} 章　{title}" if version == "full" else title
    captions = {text.SCENES.index(scene): Caption(*text.CAPTIONS[scene], name,
                                                  f"{text.DEMO_DATA}　{chosen.index(scene) + 1:02d} / {len(chosen)}")
                for scene in text.CHAPTERS[chapter][1] if scene in chosen}
    first = min(chosen.index(text.SCENES[number]) for number in captions)
    return Track(encoder, text.LANGUAGE, captions, blocks(version), first * SCENE)


def film_chapter(chapter: int, target: Path) -> None:
    """Film one chapter for both versions in this process."""
    import imageio_ffmpeg  # noqa: PLC0415 - only this tool needs it
    target.mkdir(parents=True, exist_ok=True)
    program = imageio_ffmpeg.get_ffmpeg_exe()
    os.environ["QT_SCALE_FACTOR"] = str(SCALE)  # read once, when the first window is made
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="filetree-guide-", ignore_cleanup_errors=True) as scratch:
        encoders = {version: Encoder(program, target / f"{version}-{chapter}.mp4") for version in NAMES}
        guide = Guide([track(version, chapter, encoder) for version, encoder in encoders.items()], Path(scratch))
        try:
            guide.run(tuple(text.CHAPTERS[chapter][1]))
            for encoder in encoders.values():
                encoder.close()
        except Exception:  # noqa: BLE001 - whatever went wrong is printed and ends this process
            traceback.print_exc()  # a half-driven window cannot be closed cleanly, so leave without Qt's teardown
            sys.stderr.flush()
            os._exit(1)
        taken = time.monotonic() - started
        sys.stdout.write(f"chapter {chapter + 1}: {guide.film.frames / FPS:.0f} s in {taken:.0f} s\n")
        sys.stdout.flush()
        guide.stage.close()


def subtitles(version: str) -> str:
    """The sentence of each scene as an SRT file."""
    def clock(seconds: float) -> str:
        whole, thousandths = divmod(round(seconds * 1000), 1000)
        return f"{whole // 3600:02d}:{whole // 60 % 60:02d}:{whole % 60:02d},{thousandths:03d}"

    lines = []
    for number, name in enumerate(scenes_of(version)):
        start = number * SECONDS
        lines.append(f"{number + 1}\n{clock(start)} --> {clock(start + SECONDS - _GAP)}\n"
                     f"{text.SUBTITLES.get(name, text.CAPTIONS[name][1])}\n")
    return "\n".join(lines)


def chapter_marks(version: str) -> str:
    """The title and the chapters in the form ``ffmpeg`` reads."""
    lines = [";FFMETADATA1", f"title={_TITLES[version]}", ""]
    start = 0
    if version == "full":
        for title, scenes in text.CHAPTERS:
            end = start + len(scenes) * SECONDS
            lines += ["[CHAPTER]", "TIMEBASE=1/1", f"START={start}", f"END={end}", f"title={title}", ""]
            start = end
    return "\n".join(lines)


def join(version: str, parts: Path, music: Path, target: Path) -> None:
    """Put the chapters together with the music, the chapter marks and the subtitles beside them."""
    import imageio_ffmpeg  # noqa: PLC0415 - only this tool needs it
    found = [parts / f"{version}-{chapter}.mp4" for chapter in range(len(text.CHAPTERS))]
    listing, marks = parts / f"{version}.txt", parts / f"{version}.meta"
    listing.write_text("".join(f"file '{path.name}'\n" for path in found), encoding="utf-8")
    marks.write_text(chapter_marks(version), encoding="utf-8")
    finished = parts / f"{NAMES[version]}.mp4"
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "concat", "-i", str(listing),  # noqa: S603
                    "-i", str(music), "-i", str(marks), "-map", "0:v", "-map", "1:a", "-map_metadata", "2",
                    "-map_chapters", "2", "-c", "copy", "-t", str(len(scenes_of(version)) * SECONDS),
                    "-movflags", "+faststart", str(finished)], check=True, stdin=subprocess.DEVNULL)
    target.mkdir(parents=True, exist_ok=True)
    (target / f"{NAMES[version]}.mp4").write_bytes(finished.read_bytes())
    (target / f"{NAMES[version]}.srt").write_text(subtitles(version), encoding="utf-8-sig", newline="\r\n")


def main() -> int:
    """Film every chapter, then put both versions together."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--jobs", type=int, default=3, help="chapters filmed at the same time (default: 3)")
    parser.add_argument("--music", type=Path, default=OUTPUT, help="folder with matching .m4a scores or .mp4 videos")
    parser.add_argument("--output", type=Path, default=OUTPUT, help="folder for the results, in this repository")
    parser.add_argument("--chapter", type=int, help=argparse.SUPPRESS)
    options = parser.parse_args()
    target = inside_repository(options.output)
    if options.chapter is not None:
        film_chapter(options.chapter, target)
        return 0
    build = ROOT / "build"  # the chapters are written by processes that take their folder from the command line
    build.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="filetree-guide-", dir=build) as scratch:
        parts = Path(scratch)

        def run(chapter: int) -> int:
            return subprocess.run([sys.executable, __file__, "--chapter", str(chapter), "--output", str(parts)],  # noqa: S603
                                  check=False).returncode

        with ThreadPoolExecutor(max(1, options.jobs)) as pool:
            if any(list(pool.map(run, range(len(text.CHAPTERS))))):
                return 1
        for version, name in NAMES.items():
            score = options.music / f"{name}.m4a"
            join(version, parts, score if score.is_file() else options.music / f"{name}.mp4", target)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
