"""CLI dispatcher (src/cli/main.py) contract: docstring, SUBCOMMANDS and exit codes agree."""

from __future__ import annotations

import re

from src.cli import main as cli


def _documented() -> set[str]:
    return set(re.findall(r"^    ([a-z0-9]+(?:-[a-z0-9]+)+)\s", cli.__doc__ or "", re.M))


def test_docstring_and_subcommands_match() -> None:
    documented = _documented()
    registered = set(cli.SUBCOMMANDS)
    assert documented - registered == set(), "documented but not registered"
    assert registered - documented == set(), "registered but not documented"


def test_every_handler_is_callable() -> None:
    for name, handler in cli.SUBCOMMANDS.items():
        assert callable(handler), name


def test_no_args_prints_help_and_exits_2(capsys) -> None:
    assert cli.main([]) == 2
    assert "init-episode" in capsys.readouterr().out


def test_help_flag_exits_0(capsys) -> None:
    assert cli.main(["--help"]) == 0
    assert "Subcommands" in capsys.readouterr().out


def test_unknown_subcommand_exits_2(capsys) -> None:
    assert cli.main(["no-such-subcommand"]) == 2
    captured = capsys.readouterr()
    assert "unknown subcommand: no-such-subcommand" in captured.err
    assert "Subcommands" in captured.out


def test_dispatch_passes_remaining_args(monkeypatch) -> None:
    seen: list[list[str]] = []
    monkeypatch.setitem(cli.SUBCOMMANDS, "init-episode", lambda a: seen.append(a) or 7)
    assert cli.main(["init-episode", "--x", "1"]) == 7
    assert seen == [["--x", "1"]]
