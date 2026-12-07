import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from nametrawl import cli

runner = CliRunner()


def test_ui_runs_streamlit_on_the_packaged_page(monkeypatch: pytest.MonkeyPatch) -> None:
    commands: list[list[str]] = []

    def record(command: list[str]) -> int:
        commands.append(command)
        return 0

    monkeypatch.setattr(importlib.util, "find_spec", lambda name: object())
    monkeypatch.setattr(subprocess, "call", record)

    result = runner.invoke(cli.app, ["ui"])

    assert result.exit_code == 0
    assert commands[0][:4] == [sys.executable, "-m", "streamlit", "run"]
    assert Path(commands[0][4]).parts[-2:] == ("nametrawl", "app.py")


def test_ui_explains_how_to_install_streamlit_when_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: None)

    result = runner.invoke(cli.app, ["ui"])

    assert result.exit_code == 1
    assert 'pip install "nametrawl[ui]"' in result.output
