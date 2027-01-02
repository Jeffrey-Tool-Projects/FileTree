"""The filming tools write below the repository only."""

from pathlib import Path
import sys

import pytest

from tools import make_facebook_video, make_guide_video, make_intro_media, make_tutorial_pictures
from tools.output_folder import ROOT, inside_repository


def test_folders_of_the_repository_are_resolved() -> None:
    assert inside_repository(ROOT / "build" / "x" / ".." / "drafts") == ROOT / "build" / "drafts"
    assert inside_repository(make_guide_video.OUTPUT) == make_guide_video.OUTPUT


@pytest.mark.parametrize("path", [ROOT, ROOT / "..", ROOT / "build" / ".." / ".." / "x", Path(f"{ROOT}-other") / "x"])
def test_other_folders_are_refused(path: Path) -> None:
    with pytest.raises(SystemExit, match="must be inside"):
        inside_repository(path)


@pytest.mark.parametrize("tool, option", [
    (make_facebook_video, "--output"), (make_guide_video, "--output"),
    (make_intro_media, "--output"), (make_tutorial_pictures, "--draft")])
def test_every_filming_tool_checks_its_folder_first(tool, option: str, tmp_path: Path, monkeypatch) -> None:
    outside = tmp_path / "outside"
    monkeypatch.setattr(sys, "argv", [tool.__name__, option, str(outside)])
    with pytest.raises(SystemExit, match="must be inside"):
        tool.main()
    assert not outside.exists()
