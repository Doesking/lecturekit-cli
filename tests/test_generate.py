"""第 4 层测试：understanding.json → entries.json + notes.md（含稳定 id + 溯源）。"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from lecturekit import generate  # noqa: E402


def _understanding():
    return {
        "title": "测试课",
        "summary": "一句话",
        "concepts": ["流水线", "验证门"],
        "definitions": [
            {"term": "验证门", "definition": "拦住无出处条目",
             "quote": "验证门是护城河", "start": 65.0},
        ],
        "examples": [
            {"example": "例如 5 秒重叠", "quote": "段间保留 5 秒重叠", "start": 30.0},
        ],
        "causes": [],
        "formulas": [],
        "confusions": [],
    }


def test_generate(tmp_path):
    src = tmp_path / "understand"
    src.mkdir()
    (src / "understanding.json").write_text(json.dumps(_understanding(), ensure_ascii=False))

    entries_path = generate.generate(src, tmp_path / "generate")
    data = json.loads(entries_path.read_text())
    assert len(data["entries"]) == 2  # 1 definition + 1 example

    # 稳定 id：格式 kind-8hex，唯一
    ids = [e["id"] for e in data["entries"]]
    assert all(ids) and len(set(ids)) == 2
    assert all(len(i.split("-", 1)[1]) in (8,) for i in ids)

    notes = (tmp_path / "notes.md").read_text()
    assert "# 测试课" in notes
    assert "[来源 01:05]" in notes  # 65s → 01:05
    assert "〔验证门是护城河〕" in notes  # 溯源引用
    # notes 与 entries 同批：id 集合相等
    assert set(generate.IDS_IN_TEXT(tmp_path / "notes.md")) == set(ids)


def test_stable_id_deterministic():
    # 同内容两次构建，id 相同（跨运行稳定，供导出层 join）
    a = generate.build_entries(_understanding())
    b = generate.build_entries(_understanding())
    assert [e["id"] for e in a] == [e["id"] for e in b]
