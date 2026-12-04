"""第 6 层 验证门（护城河）：逐条按稳定 id 核对溯源，拦住无出处条目。

输入: out/generate/entries.json + out/transcribe/segment_NNN.json
输出: out/verify/verify_report.json + out/sources.json + 定稿 out/notes.md

契约（Yuna 裁决：字面执行，独立进程）：
- 生产路径必须走 `python -m lecturekit.verify out/`，编排器调它、看退出码
- 每条的 quote 必须在转写文本中找到原文支撑，否则删除
- 按稳定 id 检查：kept + dropped = entries 总数；notes/sources 与 kept 的 id 集合一致
- 删掉的条目全部记入报告，不静默丢数据
- 退出码 0 = 通过可交付，1 = 不通过不许交付
- 测试可以直接 import 模块（生产路径不许绕过子进程）
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from .generate import _fmt_time, render_notes, IDS_IN_TEXT


def _load_transcript_text(transcript_dir: Path) -> str:
    texts = []
    for p in sorted(transcript_dir.glob("segment_*.json")):
        texts.append(json.loads(p.read_text()).get("text", ""))
    return "".join(texts)


def _normalize(s: str) -> str:
    """去空白/标点后比对（大小写不敏感：转写已按 canonical 纠正，
    模型输出可能仍写小写，casefold 后仍能对上）。"""
    return "".join(ch for ch in s.casefold() if not ch.isspace()
                  and ch not in "，。、；：！？,.;:!?\"'“”‘’（）()")


def _load_word_timeline(transcript_dir: Path, manifest_path: Path) -> list[tuple[str, float]]:
    """全局词时间轴：[(归一化字, 绝对秒), ...]。

    段内 words 是原始识别文本，segment["text"] 是纠正后文本（繁转简/术语）。
    用字符级 difflib 对齐两者，把纠正后的每个字映射回真实时间。
    5s 重叠会让同一句重复出现——按 manifest 段起点转绝对时间，匹配取首次出现。
    """
    import difflib  # noqa: PLC0415

    manifest = json.loads(manifest_path.read_text())
    offsets = {s["index"]: s["start"] for s in manifest["segments"]}
    timeline: list[tuple[str, float]] = []

    for p in sorted(transcript_dir.glob("segment_*.json")):
        doc = json.loads(p.read_text())
        base = offsets.get(doc.get("segment_index", 0), 0.0)

        raw_chars: list[tuple[str, float]] = []
        for w in doc.get("words", []):
            for ch in _normalize(w.get("text", "")):
                raw_chars.append((ch, base + w.get("start", 0.0)))

        target = _normalize(doc.get("text", ""))
        raw_str = "".join(c for c, _ in raw_chars)

        if not raw_str or not target:
            continue
        if raw_str == target:
            timeline.extend(raw_chars)
            continue

        sm = difflib.SequenceMatcher(None, raw_str, target, autojunk=False)
        out: list[tuple[str, float]] = []
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == "equal":
                for k in range(j2 - j1):
                    out.append((target[j1 + k], raw_chars[i1 + k][1]))
            elif tag in ("replace", "insert"):
                t = raw_chars[min(i1, len(raw_chars) - 1)][1] if raw_chars else base
                for k in range(j1, j2):
                    out.append((target[k], t))
        timeline.extend(out)
    return timeline


def _resolve_start(quote: str, timeline: list[tuple[str, float]]) -> float | None:
    """在词时间轴上找 quote 首次出现的位置，返回绝对秒；找不到返回 None。"""
    q = _normalize(quote)
    if not q or not timeline:
        return None
    chars = [c for c, _ in timeline]
    for i in range(len(chars) - len(q) + 1):
        if chars[i:i + len(q)] == list(q):
            return round(timeline[i][1], 2)
    return None


def verify(input_dir: Path, transcript_dir: Path, output_dir: Path,
           notes_md_path: Path) -> Path:
    """按 id 逐条核对 quote → verify_report.json + sources.json + 定稿 notes.md。"""
    entries_path = input_dir / "entries.json"
    if not entries_path.exists():
        raise FileNotFoundError(f"缺 {entries_path}")
    data = json.loads(entries_path.read_text())
    entries = data["entries"]

    # id 完整性：唯一、非空
    ids = [e.get("id", "") for e in entries]
    if not all(ids) or len(set(ids)) != len(ids):
        raise ValueError(f"entries.json id 缺失或重复：{len(ids)} 条 / {len(set(ids))} 唯一")

    corpus = _normalize(_load_transcript_text(transcript_dir))
    manifest_path = transcript_dir.parent / "segment" / "manifest.json"
    timeline = _load_word_timeline(transcript_dir, manifest_path) \
        if manifest_path.exists() else []

    kept, dropped, retimed, unresolved = [], [], 0, 0
    for e in entries:
        quote = e.get("quote", "")
        if quote and _normalize(quote) in corpus:
            real_start = _resolve_start(quote, timeline) if timeline else None
            if real_start is not None:
                if abs(real_start - float(e.get("start", 0))) > 0.5:
                    retimed += 1
                e["start"] = real_start
            else:
                unresolved += 1
            kept.append(e)
        else:
            dropped.append({"id": e["id"], "entry": e,
                            "reason": "quote 在转写文本中无原文支撑"})

    kept_ids = [e["id"] for e in kept]
    dropped_ids = [d["id"] for d in dropped]

    # 定稿 notes.md：只保留通过验证的条目（与 kept 的 id 集合严格一致）
    meta = {"title": data.get("title", "课堂笔记"),
            "summary": data.get("summary", ""),
            "concepts": data.get("concepts", [])}
    if kept:
        render_notes(meta, kept, notes_md_path)
    ids_in_notes = IDS_IN_TEXT(notes_md_path) if notes_md_path.exists() else []
    if set(ids_in_notes) != set(kept_ids):
        raise ValueError(
            f"notes.md 与 kept 不一致：notes={len(set(ids_in_notes))} "
            f"kept={len(set(kept_ids))}")

    # sources.json：每条保留条目的 id + 来源时间戳 + 原文
    sources = [{"id": e["id"], "kind": e["kind"], "term": e["term"],
                "start": e["start"], "source_time": _fmt_time(e["start"]),
                "quote": e["quote"]} for e in kept]
    (output_dir.parent / "sources.json").write_text(
        json.dumps(sources, ensure_ascii=False, indent=2))

    total = len(entries)
    report = {
        "version": 2,
        "entries_total": total,
        "kept": len(kept),
        "dropped": len(dropped),
        "counts_consistent": len(kept) + len(dropped) == total,
        "kept_ids": kept_ids,
        "dropped_ids": dropped_ids,
        "dropped_items": dropped,
        "timestamps": {"resolved": len(kept) - unresolved,
                       "retimed": retimed, "unresolved": unresolved},
        "passed": len(kept) > 0 and len(kept) + len(dropped) == total,
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "verify_report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2))

    print(f"[verify] entries {total} = kept {len(kept)} + dropped {len(dropped)}；"
          f"notes/sources 同批（{len(kept_ids)} 个 id）")
    print(f"[verify] 时间戳：解析 {len(kept) - unresolved}/{len(kept)} 条，"
          f"其中 {retimed} 条按词级时间戳修正")
    if dropped:
        print("[verify] ⚠ 删除明细已记入报告，不静默丢数据")
    return report_path


def main(argv: list[str] | None = None) -> int:
    """`python -m lecturekit.verify out/` —— 独立进程入口。"""
    import argparse  # noqa: PLC0415

    parser = argparse.ArgumentParser(
        prog="python -m lecturekit.verify",
        description="LectureKit 验证门（独立进程）：按 id 核对溯源，不通过不许交付")
    parser.add_argument("out", help="产物目录，如 out/")
    args = parser.parse_args(argv)

    out_dir = Path(args.out)
    try:
        report = verify(out_dir / "generate", out_dir / "transcribe",
                        out_dir / "verify", out_dir / "notes.md")
    except Exception as e:
        print(f"[verify] 失败: {e}", file=sys.stderr)
        return 1

    passed = json.loads(report.read_text()).get("passed", False)
    if not passed:
        print("[verify] ❌ 验证门不通过，学习包不许交付", file=sys.stderr)
        return 1
    print("[verify] ✅ 验证门通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
