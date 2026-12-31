"""The made-up home folder shown in the introduction video and its pictures.

Everything exists in memory only: no file is read, written, moved or deleted, and no real path, drive or
name of the machine that renders the pictures appears in them.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
import hashlib
import os
import random
import stat
from types import SimpleNamespace

from je_file_tree.core.duplicates import DuplicateGroup, DuplicateResult
from je_file_tree.core.node import Node
from je_file_tree.core.scanner import ScanProgress
from je_file_tree.core.snapshot import pack_snapshot

# The cleanup guard requires an absolute path in the host's syntax, even for in-memory footage.
HOME = "C:\\Users\\demo" if os.name == "nt" else "/home/demo"
MB = 1024 * 1024
GB = 1024 * MB
DAY = 86_400
DISK_TOTAL, DISK_FREE = 512 * GB, 38 * GB

# folder path below the home folder -> (file name, megabytes, days since the last change)
Folders = Mapping[str, tuple[tuple[str, float, int], ...]]
_FILES: Folders = {
    "Videos/CI runs": (("testrun-4k.mp4", 14_800, 96), ("regression-4k.mp4", 11_200, 95),
                           ("checkout-ui.mov", 7_900, 94)),
    "Videos/Recordings": (("release-demo.mkv", 3_400, 310), ("load-test.mkv", 3_100, 303),
                          ("screen-2025.mkv", 2_700, 420)),
    "Tools/BuildLab": (("data.vhdx", 17_400, 40), ("test.db", 7_900, 40), ("runtime.bin", 2_300, 40),
                         ("BuildLab.exe", 1_840, 40), ("compiler.dll", 960, 40)),
    "Tools/TestRunner": (("emulator.img", 2_200, 210), ("TestRunner.exe", 710, 210)),
    "Downloads": (("testrun-4k (1).mp4", 14_800, 90), ("linux-desktop.iso", 5_900, 260), ("api-142.zip", 4_700, 180),
                  ("sdk-setup.exe", 3_150, 400), ("build-setup.msi", 1_780, 350),
                  ("api-spec.pdf", 2, 12)),
    "Pictures/Panorama": tuple(
        (f"panorama-{number}.tif", 1_900 - 140 * number, 200 + number) for number in range(1, 7)),
    "Documents": (("release-plan.docx", 48, 5), ("capacity-2026.xlsx", 6, 9), ("notes.txt", 1, 1)),
    "Documents/Scans": tuple((f"archive-{year}.pdf", 1_080 - 60 * (2026 - year), 130) for year in range(2022, 2027)),
    "Fixtures/Audio": tuple((f"sample-{number:02d}.flac", 330 + 9 * number, 500) for number in range(1, 21)),
    "Projects/shop-site": (("web-141.zip", 4_100, 290), ("orders.sql", 2_650, 25), ("design.psd", 1_250, 60),
                           ("app.js", 1, 2)),
    "Projects/shop-site/node_modules": tuple((f"package-{number:02d}.js", 44, 120) for number in range(1, 40)),
    "AppData/Local/Temp": tuple((f"setup-{number:02d}.tmp", 210 + 17 * number, 30 + number) for number in range(1, 22)),
    "AppData/Local/CrashDumps": (("BuildLab.exe.4120.dmp", 2_900, 48), ("BuildLab.exe.7716.dmp", 2_300, 61)),
    "AppData/Local/Google/Chrome/User Data/Default/Cache": tuple(
        (f"f_{number:06d}", 46, 20 + number % 25) for number in range(1, 60)),
    "AppData/Local/D3DSCache": tuple((f"shader-{number:02d}.bin", 88, 33) for number in range(1, 18)),
}
_PHOTOS = 420  # small camera pictures, so that one folder holds many files


@dataclass(frozen=True, slots=True)
class Demo:
    """The finished tree and the entries the video points at, by their path below the home folder."""

    root: Node
    nodes: dict[str, Node]

    def duplicates(self) -> DuplicateResult:
        """The duplicate files of the tree, as a finished comparison of their contents would report them."""
        groups = [self.group("Videos/CI runs/testrun-4k.mp4", "Downloads/testrun-4k (1).mp4"),
                  self.group("Pictures/Camera/IMG_0412.jpg", "Pictures/Best/IMG_0412.jpg", "Documents/IMG_0412.jpg")]
        size = sum(node.size for group in groups for node in group.files)
        return DuplicateResult(groups, sum(len(group.files) for group in groups), size, 0)

    def group(self, *paths: str) -> DuplicateGroup:
        """The files at ``paths`` as copies of each other."""
        files = [self.nodes[path] for path in paths]
        digest = hashlib.blake2b(files[0].name.encode()).digest()
        return DuplicateGroup(files[0].size, files, files[0], digest)


def build(now: float, more: Folders | None = None) -> Demo:
    """The made-up folder with dates counted back from ``now``; ``more`` adds folders and changes nothing else."""
    rng = random.Random(29)  # noqa: S311 - made-up sizes for a picture, not security
    root = Node(HOME, True, children=[])
    nodes: dict[str, Node] = {}
    for folder, files in _FILES.items():
        parent = _folder(root, nodes, folder)
        for name, megabytes, days in files:
            _file(parent, nodes, f"{folder}/{name}", int(megabytes * MB) + rng.randrange(MB // 2), now - days * DAY)
    camera = _folder(root, nodes, "Pictures/Camera")
    for number in range(1, _PHOTOS + 1):
        _file(camera, nodes, f"Pictures/Camera/IMG_{number:04d}.jpg", int(rng.uniform(4, 12) * MB),
              now - rng.randint(3, 700) * DAY)
    photo, original = nodes["Pictures/Camera/IMG_0412.jpg"], nodes["Videos/CI runs/testrun-4k.mp4"]
    for path in ("Pictures/Best/IMG_0412.jpg", "Documents/IMG_0412.jpg"):
        _file(_folder(root, nodes, path.rpartition("/")[0]), nodes, path, photo.size, photo.modified)
    copy = nodes["Downloads/testrun-4k (1).mp4"]
    copy.size, copy.allocated = original.size, original.allocated
    for folder, files in (more or {}).items():
        parent = _folder(root, nodes, folder)
        for name, megabytes, days in files:
            _file(parent, nodes, f"{folder}/{name}", int(megabytes * MB), now - days * DAY)
    _add_up(root)
    return Demo(root, nodes)


def tree(home: str, folders: Folders, now: float) -> Demo:
    """Another made-up folder called ``home`` that holds exactly ``folders``."""
    root, nodes = Node(home, True, children=[]), {}
    for folder, files in folders.items():
        parent = _folder(root, nodes, folder)
        for name, megabytes, days in files:
            _file(parent, nodes, f"{folder}/{name}", round(megabytes * MB), now - days * DAY)
    _add_up(root)
    return Demo(root, nodes)


def _folder(root: Node, nodes: dict[str, Node], path: str) -> Node:
    parent, walked = root, ""
    for part in path.split("/"):
        walked = f"{walked}/{part}".lstrip("/")
        node = nodes.get(walked)
        if node is None:
            node = nodes[walked] = Node(part, True, children=[], parent=parent)
            parent.children.append(node)
        parent = node
    return parent


def _file(parent: Node, nodes: dict[str, Node], path: str, size: int, modified: float) -> None:
    node = Node(path.rpartition("/")[2], False, size=size, allocated=-(-size // 4096) * 4096, file_count=1,
                modified=modified, parent=parent)
    # What the scanner records of a file with one name; made up as well, so the space estimates have an answer.
    moment = int(modified * 1e9)
    node.snapshot = pack_snapshot(SimpleNamespace(
        st_dev=1, st_ino=len(nodes) + 1, st_size=size, st_mtime_ns=moment, st_ctime_ns=moment,
        st_mode=stat.S_IFREG, st_file_attributes=32, st_nlink=1))
    nodes[path] = node
    parent.children.append(node)


def growing(finished: Node) -> Iterator[tuple[Node, ScanProgress]]:
    """A second tree that fills with the files of ``finished`` folder by folder, as a running scan shows it."""
    root = Node(finished.name, True, children=[])
    copies, waiting = {finished: root}, [finished]
    files = folders = 0
    while waiting:
        folder = waiting.pop(0)
        copy, own, subfolders = copies[folder], [], 0
        for child in reversed(folder.children):  # the scanner learns the order only by adding up
            if child.is_dir:
                twin = Node(child.name, True, children=[], parent=copy)
                copies[child] = twin
                waiting.append(child)
                subfolders += 1
            else:
                twin = Node(child.name, False, size=child.size, allocated=child.allocated, file_count=1,
                            modified=child.modified, parent=copy)
                own.append(twin)
            copy.children.append(twin)
        files, folders = files + len(own), folders + subfolders
        size, allocated = sum(node.size for node in own), sum(node.allocated for node in own)
        above: Node | None = copy
        while above is not None:
            above.size += size
            above.allocated += allocated
            above.file_count += len(own)
            above.dir_count += subfolders
            above.children.sort(key=lambda node: -node.size)
            above = above.parent
        yield root, ScanProgress(files, folders, root.size, folder.path)


def _add_up(root: Node) -> None:
    """Give every folder its totals and order its children, deepest folders first."""
    folders = [root]
    for folder in folders:
        folders.extend(child for child in folder.children if child.is_dir)
    for folder in reversed(folders):
        folder.size = sum(child.size for child in folder.children)
        folder.allocated = sum(child.allocated for child in folder.children)
        folder.file_count = sum(child.file_count for child in folder.children)
        folder.dir_count = sum(1 + child.dir_count for child in folder.children if child.is_dir)
        folder.modified = max(child.modified for child in folder.children)
        folder.children.sort(key=lambda node: -node.size)
