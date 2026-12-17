"""Six broad file groups for organizing: pictures, videos, documents, installers, archives and the rest."""

from __future__ import annotations

from je_file_tree.core.analysis import category_of, extension_of
from je_file_tree.core.node import Node

TYPE_GROUPS = ("images", "video", "documents", "installers", "archives", "other")
# Folder names used when files are grouped by type. Plain English so a folder means the same thing on
# every computer, whatever language FileTree shows.
TYPE_FOLDERS = {"images": "Pictures", "video": "Videos", "documents": "Documents", "installers": "Installers",
                "archives": "Archives", "other": "Other"}
_INSTALLERS = frozenset({".exe", ".msi", ".msix", ".appx", ".dmg", ".pkg", ".deb", ".rpm", ".apk", ".appimage"})
_KEPT = frozenset({"images", "video", "documents", "archives"})


def type_group(node: Node) -> str:
    """One of ``TYPE_GROUPS`` for a file, from its extension."""
    extension = extension_of(node.name)
    if extension in _INSTALLERS:
        return "installers"
    category = category_of(extension)
    return category if category in _KEPT else "other"
