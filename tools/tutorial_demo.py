"""The made-up game folder of the illustrated tutorial: one story for all of its pictures.

Drive D: has 46 GB left and an update needs 70. Two old installers in the downloads are enough to make room for it.
The module answers the same questions as ``guide_demo``, whose stage shows it. Everything exists in memory only.
"""

from __future__ import annotations

from datetime import date, timedelta
import os
from pathlib import Path

from je_file_tree.core.compare import SavedFolder, SavedScan, folder_key
from je_file_tree.core.disks import DiskSurvey, Partition, PhysicalDisk
from je_file_tree.core.duplicates import DuplicateResult
from je_file_tree.core.history import HistoryEntry
from je_file_tree.core.leftovers import find_leftovers
from je_file_tree.core.media_distribution import MediaDistribution, MediaFile
from je_file_tree.core.node import Node
from je_file_tree.core.programs import Program, Programs
from je_file_tree.core.trends import ChildContribution, HistoryTrend, TrendPoint, TrendQuery
from tools import guide_demo, intro_demo
from tools.guide_demo import TRASH, forecasts, remote_result, reported_size, trash_listing  # noqa: F401 - also asked here
from tools.intro_demo import GB, MB, Demo

HOME = "D:\\Games"
DISK_TOTAL, DISK_FREE = 500 * GB, 46 * GB
INSTALLERS = ("Downloads/Client-v1.zip", "Downloads/HD-v1.7z")
_K = 1024  # megabytes in a gigabyte
_FILES: intro_demo.Folders = {
    "NightRaid": (("World.pak", 54 * _K, 20), ("Textures.pak", 33 * _K, 20), ("Audio.pak", 2_457, 20),
                  ("NightRaid.exe", 615, 20)),
    "Downloads": (("Client-v1.zip", 18 * _K, 12), ("HD-v1.7z", 9 * _K, 11), ("Maps.zip", 4 * _K, 60)),
    "Mods": (("Weather.pak", 5 * _K, 33), ("Music.pak", 3 * _K, 48)),
    "Backup": (("Maps.zip", 4 * _K, 60),),
    "Clips": (("Boss.mp4", 3 * _K, 26), ("Arena.mkv", 1_536, 45), ("Night-run.mp4", 1_336, 9)),
    "Clips/Screenshots": tuple((f"shot-{number:02d}.png", 8, 5 + number) for number in range(1, 26)),
    "Steam/steamapps/shadercache": (("NightRaid.foz", 768, 41), ("menus.foz", 384, 41)),
    "Steam/appcache/httpcache": (("pages-1.bin", 256, 52), ("pages-2.bin", 128, 52)),
    "CrashDumps": (("NightRaid.exe.4120.dmp", 512, 96),),
    "Saves": (("Slot01.sav", 512, 2), ("Slot02.sav", 512, 7)),
}
_CLIPS = {"Boss.mp4": (3840, 2160, 540, "H.265"), "Arena.mkv": (1920, 1080, 1_260, "H.264"),
          "Night-run.mp4": (3840, 2160, 235, "H.265")}
_SCREEN = (2560, 1440)
# Gigabytes of each folder in the weekly scans, oldest first; the installers arrived after the third newest one.
GROWTH = {"NightRaid": (86, 86, 88, 88, 90, 90, 90), "Downloads": (4, 4, 4, 4, 4, 31, 31),
          "Mods": (6, 6, 7, 8, 8, 8, 8), "Clips": (5, 6, 6, 6, 6, 6, 6), "Backup": (4,) * 7, "Steam": (1.5,) * 7,
          "Saves": (1,) * 7, "CrashDumps": (.5,) * 7}
WEEKS = 7
SAVED_WEEK = 4  # the scan the comparison opens, two weeks before the one on screen


def build(now: float) -> Demo:
    """The game folder with dates counted back from ``now``."""
    return intro_demo.tree(HOME, _FILES, now)


def duplicates(made: Demo) -> DuplicateResult:
    """The map pack that lies in the downloads and in the backup."""
    group = made.group("Downloads/Maps.zip", "Backup/Maps.zip")
    return DuplicateResult([group], len(group.files), sum(node.size for node in group.files), 0)


def programs(root: Node, now: float) -> Programs:
    """The game inside the scan and some programs on the other drive."""
    game = next(child for child in root.children if child.name == "NightRaid")
    rows = [Program("NightRaid", "1.8", "Demo Games", "Steam", f"{HOME}\\NightRaid", None, game, True)]
    rows += [Program(name, version, publisher, source, f"C:\\Program Files\\{name}", size * MB, None, False)
             for name, version, publisher, source, place, size in guide_demo.PROGRAMS if not place]
    return Programs(rows, len(rows), 0, find_leftovers(root, rows, now=now))


def media_result(root: Node, group: object, cancel: object) -> MediaDistribution:
    """The finished survey of clips and screenshots; ``group`` is the program's own way to add the entries up."""
    found = []
    for node in root.iter_nodes():
        if node.name in _CLIPS:
            width, height, seconds, codec = _CLIPS[node.name]
            found.append(MediaFile(node, (width, height), duration=float(seconds), codec=codec))
        elif node.name.endswith(".png"):
            found.append(MediaFile(node, _SCREEN))
    return group(found, {}, False, cancel)


def saved_scan(made: Demo, now: float) -> SavedScan:
    """The scan before the installers were downloaded; every other folder had its present size."""
    folders = {folder_key(path): SavedFolder(path, node.size) for path, node in made.nodes.items() if node.is_dir}
    folders[""] = SavedFolder("", round(_total(SAVED_WEEK)))
    folders[folder_key("Downloads")] = SavedFolder("Downloads", GROWTH["Downloads"][SAVED_WEEK] * GB)
    return SavedScan(HOME, guide_demo.day(now, 7 * (WEEKS - 1 - SAVED_WEEK)).isoformat(), folders)


def _total(week: int) -> float:
    return sum(sizes[week] for sizes in GROWTH.values()) * GB


def period(now: float) -> tuple[str, str]:
    """First and last day of the scans that ``history`` lists, as the page's date fields want them."""
    last = date.fromtimestamp(now)
    return (last - timedelta(days=7 * (WEEKS - 1))).isoformat(), last.isoformat()


def history(now: float, root: Node) -> HistoryTrend:
    """One retained scan a week; the newest is the one on screen."""
    sizes = [round(_total(week)) for week in range(WEEKS)]
    entries = [HistoryEntry(Path(f"scan-{week}.json"), HOME, guide_demo.day(now, 7 * (WEEKS - 1 - week)).isoformat(),
                            size, size, False, 9_000 + 40 * week) for week, size in enumerate(sizes)]
    points = tuple(TrendPoint(entry, entry.size, entry.size - before if before else None, None)
                   for entry, before in zip(entries, [0, *sizes], strict=False))
    children = tuple(ChildContribution(name, round(found[0] * GB), round(found[-1] * GB),
                                       round((found[-1] - found[0]) * GB), None) for name, found in GROWTH.items())
    series = tuple((name, tuple(round(size * GB) for size in found)) for name, found in GROWTH.items())
    return HistoryTrend(TrendQuery(root.name if os.name == "nt" else "/srv/games"), points, children,
                        sizes[-1] - sizes[0], len(points), 0, False, len(children), series=series)


def disks(*, cancel: object = None) -> DiskSurvey:  # noqa: ARG001 - the dialog hands every provider its cancel event
    """The disk with the games and the one Windows is on."""
    def disk(number: int, name: str, size: int, hours: int, label: str, mount: str) -> PhysicalDisk:
        part = Partition(1, MB, size, "Basic", label, (mount,), "NTFS")
        return PhysicalDisk(f"\\\\.\\PhysicalDrive{number}", name, "NVMe", "ssd", size, "healthy", "GPT", 36 + number,
                            2 + 3 * number, hours, "reported", (part,))

    return DiskSurvey((disk(0, "Demo SSD 1000", 1000 * GB, 3_120, "Windows", "C:\\"),
                       disk(1, "Demo SSD 500", DISK_TOTAL, 850, "Games", "D:\\")))
