"""M2 组装层测试：五件套归位到 out 根目录。"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from lecturekit import pipeline  # noqa: E402


def _seed(out: Path) -> None:
    """模拟验证门产出：notes.md + sources.json（根）+ verify_report.json（verify/）"""
    out.mkdir(parents=True, exist_ok=True)
    (out / "notes.md").write_text("# 课堂笔记\n", encoding="utf-8")
    (out / "sources.json").write_text(json.dumps([{"id": "def-1"}], ensure_ascii=False),
                                    encoding="utf-8")
    vdir = out / "verify"
    vdir.mkdir(exist_ok=True)
    (vdir / "verify_report.json").write_text(
        json.dumps({"kept": 1, "dropped": 0}, ensure_ascii=False), encoding="utf-8")


def test_assemble_full_package(tmp_path):
    _seed(tmp_path / "out")
    export_dir = tmp_path / "out" / "export"
    export_dir.mkdir()
    (export_dir / "deck.apkg").write_bytes(b"PK\x05\x06" + b"\x00" * 18)
    (export_dir / "quiz.md").write_text("# 测验\n", encoding="utf-8")
    (export_dir / "sources.json").write_text(json.dumps([{"id": "def-1"}], ensure_ascii=False),
                                            encoding="utf-8")

    placed = pipeline.assemble(tmp_path / "out")
    names = {p.name for p in placed}
    assert {"notes.md", "deck.apkg", "quiz.md", "sources.json",
            "verify_report.json"} <= names
    # 根目录五件齐全
    for f in ("notes.md", "deck.apkg", "quiz.md", "sources.json", "verify_report.json"):
        assert (tmp_path / "out" / f).exists()


def test_assemble_without_export(tmp_path):
    """AWS export 未交付时：notes/sources/verify_report 仍组装，export 件告警不失败。"""
    _seed(tmp_path / "out")
    placed = pipeline.assemble(tmp_path / "out")
    names = {p.name for p in placed}
    assert {"notes.md", "sources.json", "verify_report.json"} <= names
    assert "deck.apkg" not in names and "quiz.md" not in names


def test_assemble_idempotent(tmp_path):
    _seed(tmp_path / "out")
    export_dir = tmp_path / "out" / "export"
    export_dir.mkdir()
    (export_dir / "deck.apkg").write_bytes(b"apkg")
    first = pipeline.assemble(tmp_path / "out")
    second = pipeline.assemble(tmp_path / "out")
    assert {p.name for p in first} == {p.name for p in second}
