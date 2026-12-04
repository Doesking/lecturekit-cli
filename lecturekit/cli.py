"""LectureKit CLI 入口。

契约（Yuna 裁决）：
- `lecturekit --help` 可跑
- `lecturekit examples/中文课5分钟.mp3` 裸调用 = 一条命令跑全流程（DoD 1）
- 单层命令接受原始输入、自动补齐前置层：`lecturekit transcribe in.mp3`
- 但每层输出必须落 out/<stage>/，不许内存传数据
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

from . import __version__

SUBCOMMANDS = {"run", "segment", "transcribe", "understand", "generate", "verify", "export"}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lecturekit",
        description="本地课堂录音 → 学习包引擎（切分/转写/理解/生成/验证/导出，全本地免费）",
        epilog="示例: lecturekit examples/中文课5分钟.mp3  （等价于 lecturekit run ...）",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    def _common(p: argparse.ArgumentParser, with_source: bool = True):
        if with_source:
            p.add_argument("source", nargs="?", default=None,
                           help="原始录音（给了就自动补齐前置层）")
        p.add_argument("--out", default="out", help="产物目录（默认 ./out）")
        p.add_argument("--glossary", default=None,
                       help="术语表 txt（UTF-8，一行一词）；默认 glossary.txt")
        return p

    _common(sub.add_parser("run", help="一条命令跑完整流水线：录音 → 学习包"), True)

    _common(sub.add_parser("segment", help="只跑第 1 层：切分录音"), True)
    _common(sub.add_parser("transcribe", help="只跑第 2 层：转写（可给原始录音）"), True)
    _common(sub.add_parser("understand", help="只跑第 3 层：结构化抽取（可给原始录音）"), True)
    _common(sub.add_parser("generate", help="只跑第 4 层：笔记生成（可给原始录音）"), True)

    p_ver = sub.add_parser("verify", help="只跑第 6 层：验证门（独立进程）")
    p_ver.add_argument("out_pos", nargs="?", default=None, help="产物目录（同 --out）")
    p_ver.add_argument("--out", default="out")

    p_ex = sub.add_parser("export", help="只跑第 5 层：导出学习包")
    p_ex.add_argument("--out", default="out")

    return parser


def _ensure_input(source: Path, out: Path) -> Path:
    """原始录音拷入 out/input/（第 1 层输入目录）。"""
    input_dir = out / "input"
    input_dir.mkdir(parents=True, exist_ok=True)
    dst = input_dir / source.name
    if not dst.exists() or dst.stat().st_mtime < source.stat().st_mtime:
        shutil.copy2(source, dst)
    return input_dir


def _ensure_segment(source: Path | None, out: Path) -> None:
    from . import segment
    manifest = out / "segment" / "manifest.json"
    if manifest.exists():
        return
    if source is None:
        raise FileNotFoundError(f"缺 {manifest}，且未提供原始录音；请给 source 或先跑 segment")
    segment.segment(_ensure_input(source, out), out / "segment")


def _ensure_transcript(source: Path | None, out: Path, glossary: Path | None) -> None:
    from . import transcribe
    segments = sorted((out / "transcribe").glob("segment_*.json")) \
        if (out / "transcribe").exists() else []
    if segments:
        return
    _ensure_segment(source, out)
    transcribe.transcribe(out / "segment", out / "transcribe", glossary)


def _ensure_understand(source: Path | None, out: Path, glossary: Path | None) -> None:
    from . import understand, transcribe
    if (out / "understand" / "understanding.json").exists():
        return
    _ensure_transcript(source, out, glossary)
    terms = transcribe.load_glossary(glossary)
    understand.understand(out / "transcribe", out / "understand", terms=terms)


def _ensure_generate(source: Path | None, out: Path, glossary: Path | None) -> None:
    from . import generate
    if (out / "generate" / "entries.json").exists():
        return
    _ensure_understand(source, out, glossary)
    generate.generate(out / "understand", out / "generate")


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    # 裸调用：lecturekit 录音.mp3 → run
    if argv and argv[0] not in SUBCOMMANDS and not argv[0].startswith("-"):
        argv = ["run"] + argv

    args = build_parser().parse_args(argv)
    cmd, out = args.command, Path(args.out)
    glossary = Path(args.glossary) if getattr(args, "glossary", None) else None
    if glossary is None and Path("glossary.txt").is_file():
        glossary = Path("glossary.txt")

    try:
        if cmd == "run":
            source = Path(args.source) if args.source else None
            if source is None or not source.is_file():
                print(f"错误: 找不到录音文件 {source}", file=sys.stderr)
                return 2
            from .pipeline import run_pipeline, reset
            reset(out)
            notes_md = run_pipeline(source, out, glossary)
            print(f"📝 学习包已生成: {notes_md}")
            return 0

        source = Path(args.source) if getattr(args, "source", None) else None
        if source is not None and not source.is_file():
            print(f"错误: 找不到录音文件 {source}", file=sys.stderr)
            return 2

        if cmd == "segment":
            from . import segment
            if source is None:
                print("错误: segment 需要原始录音文件", file=sys.stderr)
                return 2
            p = segment.segment(_ensure_input(source, out), out / "segment")
            print(f"切分完成: {p}")
            return 0

        if cmd == "transcribe":
            from . import transcribe
            _ensure_segment(source, out)
            p = transcribe.transcribe(out / "segment", out / "transcribe", glossary)
            print(f"转写完成: {len(p)} 段")
            return 0

        if cmd == "understand":
            from . import understand
            _ensure_understand(source, out, glossary)
            print("理解完成: understand/understanding.json")
            return 0

        if cmd == "generate":
            from . import generate
            _ensure_generate(source, out, glossary)
            print("生成完成: generate/entries.json + notes.md")
            return 0

        if cmd == "verify":
            # 独立进程（护城河）：生产路径不许 import 直调
            target = args.out_pos or args.out
            return subprocess.run(
                [sys.executable, "-m", "lecturekit.verify", target]).returncode

        if cmd == "export":
            from . import export
            p = export.export(out)
            print(f"导出完成: {p}")
            return 0
    except Exception as e:  # 各层已抛出带上下文的中文异常
        print(f"错误: {e}", file=sys.stderr)
        return 1

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
