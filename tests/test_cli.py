"""CLI 冒烟测试：--help / --version / 裸调用 / 缺文件报错。"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from lecturekit.cli import main  # noqa: E402


def test_help(capsys):
    with pytest.raises(SystemExit) as e:
        main(["--help"])
    assert e.value.code == 0
    out = capsys.readouterr().out
    assert "run" in out and "lecturekit" in out


def test_version(capsys):
    with pytest.raises(SystemExit) as e:
        main(["--version"])
    assert e.value.code == 0
    assert "0.1.0" in capsys.readouterr().out


def test_run_missing_file(capsys):
    assert main(["run", "不存在的.m4a"]) == 2
    assert "找不到" in capsys.readouterr().err


def test_bare_invocation_missing_file(capsys):
    # DoD 1：lecturekit 录音.mp3 裸调用等价 run；缺文件返回 2
    assert main(["不存在的裸调用.m4a"]) == 2
    assert "找不到" in capsys.readouterr().err


def test_subcommand_has_glossary_option(capsys):
    with pytest.raises(SystemExit):
        main(["transcribe", "--help"])
    assert "--glossary" in capsys.readouterr().out
