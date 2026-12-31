"""More made-up data for the feature videos: everything the pages beyond the introduction show.

The folder is the one of ``intro_demo`` with development, model and leftover folders added. Programs, drives, disks,
earlier scans and other computers are made up here as well, so no page has to ask this machine.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from datetime import datetime, timedelta, UTC
import math
import os
from pathlib import Path
import time

from je_file_tree.core.compare import SavedFolder, SavedScan, folder_key
from je_file_tree.core.disks import DiskSurvey, Partition, PhysicalDisk
from je_file_tree.core.forecast import Sample, forecast, recent_series
from je_file_tree.core.history import HistoryEntry
from je_file_tree.core.leftovers import find_leftovers
from je_file_tree.core.media_distribution import MediaDistribution, MediaFile
from je_file_tree.core.node import Node
from je_file_tree.core.programs import Program, Programs
from je_file_tree.core.remote_scan import RemoteFile, RemoteProgress, RemoteResult
from je_file_tree.core.trash_items import TrashItem, TrashListing
from je_file_tree.core.trash_size import TrashUsage
from je_file_tree.core.trends import ChildContribution, HistoryTrend, TrendPoint, TrendQuery
from tools import intro_demo
from tools.intro_demo import DAY, DISK_TOTAL, GB, HOME, MB, Demo

_NOTES = """Release checklist
=================

- 發布前檢查建置警告
- Verify the release build
- Archive the test recordings
- Check both copies of testrun-4k.mp4

Capacity plan in capacity-2026.xlsx
"""

# The warning is inside an ordinary preview. The cache miss needs a jump past both preview limits.
_BUILD_142 = "".join(f"[compile] src/part-{n:04}.cpp -> obj/part-{n:04}.obj\r\n" for n in range(1, 2049))
_BUILD_142 += "[link] CACHE MISS for renderer.lib\r\n[link] rebuilt renderer.lib\r\nBUILD SUCCESSFUL\r\n"

SEARCH_FILES = {
    "notes.txt": _NOTES.encode("cp950"),
    "CMakeLists.txt": "# 天氣模組的建置說明\n# weather / renderer.cpp\n".encode("cp950"),
    "build-141.log": b"BUILD FAILED\nmissing fixture\nSummary: BUILD FAILED\n",
    "build-142.log": _BUILD_142.encode("ascii"),
}

_POINTER = 71 / MB  # a worktree's .git file holds one short line
_MORE: intro_demo.Folders = {
    "ComfyUI/models/checkpoints": (("base-model.safetensors", 6_620, 75), ("refiner.safetensors", 5_930, 75)),
    ".cache/huggingface/hub/models--demo--speech": (("model.bin", 2_940, 140),),
    ".ollama/models/blobs": (("sha256-4f1c90", 4_680, 52), ("sha256-9b2e17", 1_990, 88)),
    "Projects/shop-site": (("package.json", .004, 15),),
    "Projects/shop-site/.git/objects/pack": (("pack-7d31.pack", 890, 6),),
    "Projects/weather-app": (("map-tiles.db", 640, 14), ("main.py", .1, 4), ("pyproject.toml", .002, 6)),
    "Projects/weather-app/native": (("CMakeLists.txt", .006, 8), ("renderer.cpp", .14, 4)),
    "Projects/weather-app/native/cmake-build-debug": (("renderer.obj", 627, 4), ("weather.pdb", 195, 4)),
    "Projects/weather-app/.git/objects/pack": (("pack-a4c2.pack", 412, 4),),
    "Projects/weather-app/.worktrees/old-login": ((".git", _POINTER, 160), ("build.zip", 1_260, 160)),
    "Projects/weather-app/.worktrees/new-radar": ((".git", _POINTER, 1), ("map-tiles.db", 640, 1)),
    "Projects/photo-site/.git/objects/pack": (("pack-19ef.pack", 1_730, 44),),
    "Projects/photo-site": (("gallery.psd", 780, 44),),
    "AppData/Local/Docker/wsl/disk": (("docker_data.vhdx", 14_300, 3),),
    "AppData/Local/npm-cache/_cacache": (("content-v2.bin", 2_140, 9),),
    "AppData/Local/pip/Cache/http-v2": (("wheels.bin", 1_320, 17),),
    ".cache/pip/wheels": (("demo.whl", 284, 31),),
    ".gradle/caches/modules-2": (("files-2.1.bin", 3_380, 58),),
    ".nuget/packages/sample": (("sample.nupkg", 1_710, 73),),
    "AppData/Local/ms-playwright/chromium": (("chrome.dll", 910, 36),),
    "AppData/Local/Clip Cutter": (("render-cache.bin", 1_940, 380), ("ClipCutter.exe", 160, 380)),
    "AppData/Roaming/Old Notes": (("notes.db", 620, 410),),
    "AppData/Local/Old IDE/Snapshots": (("editor-1.bak", 42, 520), ("editor-2.bak", 38, 520)),
}
PROGRAMS = (("BuildLab", "2.4", "Demo Tools", "Windows", "Tools/BuildLab", 0),
             ("TestRunner", "1.9", "Demo Tools", "Windows", "Tools/TestRunner", 0),
             ("Studio Office", "2026", "Studio Office", "Windows", "", 5_340),
             ("Photo Tool", "8.1", "Bright Pixels", "Windows", "", 3_870),
             ("Map Viewer", "5.0", "Open Atlas", "Windows", "", 2_260),
             ("Video Player", "3.2", "Tiny Media", "Windows", "", 410),
             ("Backup Helper", "4.6", "Safe Copy", "Windows", "", 180))
_CLIPS = {"testrun-4k.mp4": (3840, 2160, 2_160, "H.265"), "testrun-4k (1).mp4": (3840, 2160, 2_160, "H.265"),
          "regression-4k.mp4": (3840, 2160, 1_640, "H.265"), "checkout-ui.mov": (2560, 1440, 1_310, "H.264"),
          "release-demo.mkv": (1920, 1080, 5_460, "H.264"), "load-test.mkv": (1920, 1080, 4_980, "H.264"),
          "screen-2025.mkv": (1920, 1080, 780, "AV1")}
_PANORAMA, _PHOTO, _UPRIGHT = (16_000, 4_000), (4_032, 3_024), (3_024, 4_032)
_UPRIGHT_EVERY = 4
GROWTH = (141.0, 143.5, 147.0, 155.0, 166.6, 171.0, 182.0, 196.0)  # GB in earlier scans, one a week


def build(now: float) -> Demo:
    """The folder of the introduction and the folders the other pages look for."""
    return intro_demo.build(now, _MORE)


def programs(root: Node, now: float) -> Programs:
    """What Windows would list as installed, and the folders no listed program seems to own."""
    def found(place: str) -> Node | None:
        node: Node | None = root
        for part in place.split("/") if place else ():
            node = next((child for child in node.children if child.name == part), None) if node else None
        return node if place else None

    rows = [Program(name, version, publisher, source,
                    f"{HOME}\\{place.replace('/', chr(92))}" if place else f"C:\\Program Files\\{name}",
                    size * MB or None, found(place), bool(place))
            for name, version, publisher, source, place, size in PROGRAMS]
    return Programs(rows, len(rows), 0, find_leftovers(root, rows, now=now))


def reported_size(location: str) -> int:
    """What measuring the folder of a program outside the scan would add up to."""
    name = location.rpartition("\\")[2]
    return next((int(size * 1.08) * MB for title, *_rest, size in PROGRAMS if title == name), 0)


def media(root: Node) -> Iterator[MediaFile]:
    """Picture and film headers of the folder, as reading them would report."""
    for number, node in enumerate(node for node in root.iter_nodes() if not node.is_dir):
        suffix = node.name.rpartition(".")[2].lower()
        if node.name in _CLIPS:
            width, height, seconds, codec = _CLIPS[node.name]
            yield MediaFile(node, (width, height), duration=float(seconds), codec=codec)
        elif suffix == "tif":
            yield MediaFile(node, _PANORAMA)
        elif suffix == "jpg":
            yield MediaFile(node, _PHOTO if number % _UPRIGHT_EVERY else _UPRIGHT)


def media_result(root: Node, group: object, cancel: object) -> MediaDistribution:
    """The finished survey; ``group`` is the program's own way to add the entries up."""
    return group(list(media(root)), {}, False, cancel)


def saved_scan(demo: Demo, now: float, days: int = 28) -> SavedScan:
    """The same folder some weeks earlier: smaller downloads and videos, and one project not there yet."""
    share = {"Downloads": .14, "Videos": .62, "Videos/CI runs": .47, "AppData": .81,
             "AppData/Local": .8, "AppData/Local/Temp": .35, "AppData/Local/CrashDumps": .5,
             "Tools": 1.18, "Tools/TestRunner": 2.6}
    folders, stack = {"": SavedFolder("", 0)}, [(demo.root, "")]
    while stack:
        folder, path = stack.pop()
        for child in folder.children:
            if child.is_dir and child.name != "photo-site":
                below = f"{path}/{child.name}".lstrip("/")
                size = round(child.size * share.get(below, 1))
                folders[folder_key(below)] = SavedFolder(below, size, below.count("/") + 1)
                stack.append((child, below))
    top = sum(item.size for item in folders.values() if item.path and "/" not in item.path)
    folders[""] = SavedFolder("", top)
    return SavedScan(HOME, day(now, days).isoformat(), folders)


def day(now: float, days: float) -> datetime:
    """A moment on the evening of an earlier day."""
    return (datetime.fromtimestamp(now, UTC) - timedelta(days=days)).replace(hour=12, minute=30, second=0,
                                                                                      microsecond=0)


def history(now: float, root: Node) -> HistoryTrend:
    """One retained scan a week, growing faster towards the end."""
    sizes = [round(value * GB) for value in GROWTH] + [root.size]
    entries = [HistoryEntry(Path(f"scan-{number}.json"), HOME, day(now, 7 * (len(sizes) - 1 - number)).isoformat(),
                            size, size, False, 240_000 + 900 * number) for number, size in enumerate(sizes)]
    points = tuple(TrendPoint(entry, entry.size, entry.size - before if before else None, None)
                   for entry, before in zip(entries, [0, *sizes], strict=False))
    names = {"Downloads": (2.1, 29.6), "Videos": (26.0, 42.1), "AppData": (27.1, 38.3), "ComfyUI": (0, 12.3),
             "Projects": (14.3, 15.7), "Tools": (32.5, 32.5), "Pictures": (11.6, 11.6), "Fixtures": (8.3, 8.3)}
    children = tuple(ChildContribution(name, round(first * GB), round(last * GB), round((last - first) * GB), None)
                     for name, (first, last) in names.items())
    steps = [(size - sizes[0]) / (sizes[-1] - sizes[0]) for size in sizes]
    series = tuple((name, tuple(round((first + (last - first) * step) * GB) for step in steps))
                   for name, (first, last) in names.items())
    return HistoryTrend(TrendQuery(HOME if os.name == "nt" else "/home/demo"), points, children,
                        sizes[-1] - sizes[0], len(points), 0, False, len(children), series=series)


def disks(*, cancel: object = None) -> DiskSurvey:  # noqa: ARG001 - the dialog hands every provider its cancel event
    """Two healthy solid-state disks and an ageing hard disk."""
    def part(index: int, size: int, label: str, mount: str) -> Partition:
        return Partition(index, None, size, "", label, (mount,) if mount else (), "NTFS")

    return DiskSurvey((
        PhysicalDisk("\\\\.\\PhysicalDrive0", "Demo SSD 512", "NVMe", "ssd", DISK_TOTAL, "healthy", "GPT", 41, 7,
                     5_120, "reported", (part(1, DISK_TOTAL, "Windows", "C:\\"),)),
        PhysicalDisk("\\\\.\\PhysicalDrive1", "Demo SSD 2000", "NVMe", "ssd", 2000 * GB, "healthy", "GPT", 38, 3,
                     2_860, "reported", (part(1, 2000 * GB, "Data", "D:\\"),)),
        PhysicalDisk("\\\\.\\PhysicalDrive2", "Demo HDD 4000", "SATA", "hdd", 4000 * GB, "warning", "GPT", 47, None,
                     38_400, "reported", (part(1, 4000 * GB, "Backup", "E:\\"),))))


TRASH = TrashUsage(round(23.4 * GB), 6, True)


def trash_listing(now: float, root: str) -> TrashListing:
    """What the Recycle Bin of the first drive holds; the others are empty."""
    rows = (("testrun-4k (2).mp4", "Downloads", 14_800, 1), ("old-backup.zip", "Documents", 4_720, 2),
            ("trial-video.mov", "Videos\\Recordings", 2_910, 4), ("setup-2024.exe", "Downloads", 1_380, 9),
            ("IMG_0387.jpg", "Pictures\\Camera", 9, 11), ("notes-old.txt", "Documents", 1, 16))
    return TrashListing(tuple(TrashItem(name, f"{HOME}\\{folder}\\{name}", size * MB, now - days * DAY)
                              for name, folder, size, days in rows if root[:1].upper() == "C"), True)


def forecasts(rows: list, now: float) -> list:
    """The drives ``rows`` with a forecast the program's own rules make from sixty made-up days."""
    found = []
    for row, daily in zip(rows, (1.35, .9, .2), strict=True):
        samples = [Sample(now - day * DAY, round(row.used - (day * daily + .6 * math.sin(day)) * GB), row.total)
                   for day in range(60, -1, -1)]
        trend = tuple(sample.used / sample.total for sample in recent_series(samples, now))
        found.append(replace(row, forecast=forecast(samples, now), trend=trend))
    return found


def remote_result(root: Node) -> RemoteResult:
    """A media server measured over SSH."""
    names = (("films/holiday-2024.mkv", 18.4, 420), ("films/concert.mkv", 12.7, 260), ("backup/laptop-01.img", 9.8, 31),
             ("backup/laptop-02.img", 9.1, 30), ("build/release-141.zip", 6.2, 900), ("logs/web.log", 2.3, 1))
    moment = time.time()
    largest = [RemoteFile(name, round(size * GB), moment - days * DAY) for name, size, days in names]
    return RemoteResult("demo@server.example:/srv", RemoteProgress(1_284, 48_620, round(212.6 * GB), 0), largest, 6.8,
                        root)


def computers(now: float) -> list[tuple[str, SavedScan]]:
    """Saved scans of three computers with the same folders."""
    sizes = {"Laptop": (29.6, 42.1, 38.3, 15.7, 11.6), "Office PC": (8.4, 3.2, 27.9, 34.8, 2.1),
             "Media PC": (4.7, 118.3, 12.6, .4, 46.9)}
    found = []
    for number, (label, values) in enumerate(sizes.items()):
        parts = dict(zip(("Downloads", "Videos", "AppData", "Projects", "Pictures"), values, strict=True))
        folders = {folder_key(name): SavedFolder(name, round(size * GB), 1) for name, size in parts.items()}
        folders[""] = SavedFolder("", sum(folder.size for folder in folders.values()))
        found.append((label, SavedScan(HOME, day(now, 1 + number).isoformat(), folders)))
    return found
