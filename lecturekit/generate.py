"""第 4 层 生成：结构化理解 JSON → 学习包条目（带稳定 id）+ 笔记。

输入: out/understand/understanding.json
输出: out/generate/entries.json + out/notes.md（初稿）

契约（Yuna 总设计 4.1 第 4 层 + v2 对齐裁决）：
- 笔记结构 概念→定义→例子→易混点，每条带 [来源 mm:ss] + 原文短引用
- 每条条目有稳定 id：entries.json、notes.md、sources.json 三处一致，
  导出层（AWS，M2）靠 id 做 join
- entries.json 与 notes.md 必须同批同数：id 集合完全相等
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

KIND_PREFIX = {
    "definition": "def",
    "cause": "cause",
    "formula": "formula",
    "example": "example",
    "confusion": "confusion",
}

ID_RE = re.compile(r"<!-- id: ([a-z]+-[0-9a-f]{8}(?:-\d+)?) -->")


def _fmt_time(seconds: float) -> str:
    m, s = divmod(int(seconds), 60)
    return f"{m:02d}:{s:02d}"


def _stable_id(kind: str, term: str, quote: str, seen: set[str]) -> str:
    """稳定 id：同内容跨运行不变（kind+term+quote 哈希），冲突加序号。"""
    digest = hashlib.sha1(f"{kind}|{term}|{quote}".encode()).hexdigest()[:8]
    base = f"{KIND_PREFIX.get(kind, kind)}-{digest}"
    eid, n = base, 2
    while eid in seen:
        eid = f"{base}-{n}"
        n += 1
    seen.add(eid)
    return eid


def build_entries(data: dict) -> list[dict]:
    """understanding JSON → 条目列表（每条含稳定 id）。"""
    entries: list[dict] = []
    seen: set[str] = set()

    def add(kind: str, term: str, text: str, quote: str, start: float) -> None:
        entries.append({
            "id": _stable_id(kind, term, quote, seen),
            "kind": kind, "term": term, "text": text,
            "quote": quote, "start": start,
        })

    for d in data.get("definitions", []):
        add("definition", d.get("term", ""), d.get("definition", ""),
            d.get("quote", ""), d.get("start", 0))
    for c in data.get("causes", []):
        add("cause", f"{c.get('cause','')} → {c.get('effect','')}",
            f"{c.get('cause','')} 导致 {c.get('effect','')}",
            c.get("quote", ""), c.get("start", 0))
    for f in data.get("formulas", []):
        add("formula", f.get("name", ""), f.get("expression", ""),
            f.get("quote", ""), f.get("start", 0))
    for e in data.get("examples", []):
        add("example", "例子", e.get("example", ""),
            e.get("quote", ""), e.get("start", 0))
    for c in data.get("confusions", []):
        add("confusion", " / ".join(c.get("pair", [])), c.get("distinction", ""),
            c.get("quote", ""), c.get("start", 0))
    return entries


def generate(input_dir: Path, output_dir: Path) -> Path:
    """understanding.json → entries.json + notes.md 初稿。返回 entries.json 路径。"""
    src = input_dir / "understanding.json"
    if not src.exists():
        raise FileNotFoundError(f"缺 {src}")
    data = json.loads(src.read_text())

    entries = build_entries(data)
    meta = {"title": data.get("title", "课堂笔记"),
            "summary": data.get("summary", ""),
            "concepts": data.get("concepts", [])}

    output_dir.mkdir(parents=True, exist_ok=True)
    entries_path = output_dir / "entries.json"
    payload = {"version": 2, **meta, "entries": entries}
    entries_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2))

    notes_md = output_dir.parent / "notes.md"
    render_notes(meta, entries, notes_md)

    # 对齐自检：entries 与 notes 中的 id 集合必须完全相等
    ids_in_json = {e["id"] for e in entries}
    ids_in_md = set(IDS_IN_TEXT(notes_md))
    if ids_in_json != ids_in_md:
        raise RuntimeError(
            f"entries.json 与 notes.md 不同批：json={len(ids_in_json)} "
            f"md={len(ids_in_md)} 差集={ids_in_json ^ ids_in_md}")

    print(f"[generate] {len(entries)} 条结构化条目（id 已对齐）→ entries.json + notes.md")
    return entries_path


def IDS_IN_TEXT(md_path: Path) -> list[str]:
    return ID_RE.findall(md_path.read_text())


def render_notes(meta: dict, entries: list[dict], md_path: Path) -> None:
    """渲染笔记：每条末尾带不可见 id 注释（导出层按 id join，渲染不显示）。"""
    lines = [f"# {meta.get('title', '课堂笔记')}", ""]
    if meta.get("summary"):
        lines += [f"> {meta['summary']}", ""]
    concepts = meta.get("concepts", [])
    if concepts:
        lines += ["## 概念清单", ""]
        lines += [f"- {c}" for c in concepts] + [""]

    groups = {"definition": "定义", "cause": "因果", "formula": "公式",
              "example": "例子", "confusion": "易混点"}
    for kind, heading in groups.items():
        items = [e for e in entries if e["kind"] == kind]
        if not items:
            continue
        lines += [f"## {heading}", ""]
        for e in items:
            lines.append(
                f"- **{e['term']}**：{e['text']} 〔{e['quote']}〕 "
                f"[来源 {_fmt_time(e['start'])}] <!-- id: {e['id']} -->")
        lines.append("")
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text("\n".join(lines))
