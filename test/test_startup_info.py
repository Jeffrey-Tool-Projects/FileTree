"""Asking for launch examples must never turn a subcommand into a scan request."""

from io import BytesIO, TextIOWrapper
from types import SimpleNamespace

import pytest

from je_file_tree import __version__, cli
from je_file_tree.gui import app, i18n, startup_info
from je_file_tree.gui.startup_search import startup_search


@pytest.mark.parametrize("locale", ["en_US", "zh_TW", "zh_CN", "ko_KR", "ja_JP"])
@pytest.mark.parametrize("args", [
    ["--help"], ["-h"], ["search", "--help"], ["--portable", "--open-search", "--help"],
    ["scan", "private-build", "--help"], ["--open-changes", "-h"],
])
def test_help_never_reads_settings_or_opens_the_workspace(locale, args, monkeypatch, capsys):
    before = i18n.current_language()
    monkeypatch.setattr(app, "claim_taskbar_button", lambda: pytest.fail("started GUI"))
    monkeypatch.setattr(startup_info, "QLocale", SimpleNamespace(system=lambda: SimpleNamespace(name=lambda: locale)))
    assert app.main(args) == 0
    output = capsys.readouterr().out
    assert i18n.current_language() == before
    assert i18n.STRINGS[i18n.match_language(locale)]["welcome_title"] in output
    assert "private-build" not in output and __version__ in output
    assert all(s in output for s in ("--open-search", "--open-scans", "--open-changes", "--growth-file",
                                     "je-file-tree-cli search --help", "python -m je_file_tree.cli search --help"))


@pytest.mark.parametrize("flags, expected", [
    (["--contains", "-h"], "-h"), (["--contains=--help"], "--help"),
    (["--contains=--version"], "--version"), (["--name", "-h"], "-h"),
])
def test_help_text_inside_a_search_stays_literal(flags, expected):
    args = ["--open-search", ".", *flags]
    assert not startup_info.show_information(args)
    request = startup_search(args)
    assert expected in (request.name, request.text)


def test_windowed_launcher_displays_help_without_a_console(qapp, monkeypatch):
    messages = []
    monkeypatch.setattr(startup_info, "sys", SimpleNamespace(stdout=None, argv=["je-file-tree"]))
    monkeypatch.setattr(app, "claim_taskbar_button", lambda: pytest.fail("started GUI"))
    monkeypatch.setattr(app.QMessageBox, "information", lambda _parent, title, body: messages.append((title, body)))
    assert app.main(["--help"]) == 0 and app.main(["--version"]) == 0
    assert len(messages) == 2 and "--open-search" in messages[0][1]
    assert messages[1][1] == f"FileTree {__version__}"


def test_non_unicode_console_still_gets_usable_commands(monkeypatch):
    raw = BytesIO()
    output = TextIOWrapper(raw, encoding="ascii", write_through=True)
    monkeypatch.setattr(startup_info, "sys", SimpleNamespace(stdout=output, platform="win32"))
    monkeypatch.setattr(startup_info, "QLocale", SimpleNamespace(system=lambda: SimpleNamespace(name=lambda: "zh_TW")))
    assert app.main(["--help"]) == 0
    assert "python -m je_file_tree.cli search --help" in raw.getvalue().decode("ascii")


def test_both_entry_points_report_the_same_version_without_opening_files(monkeypatch, capsys):
    monkeypatch.setattr(app, "claim_taskbar_button", lambda: pytest.fail("started GUI"))
    monkeypatch.setattr(cli, "_execute", lambda _args: pytest.fail("started CLI scan"))
    assert app.main(["--version"]) == 0
    info = capsys.readouterr().out
    with pytest.raises(SystemExit) as stopped:
        cli.main(["--version"])
    assert stopped.value.code == 0 and capsys.readouterr().out == info == f"FileTree {__version__}\n"
