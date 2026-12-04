"""编排器：一条命令串起 input→segment→transcribe→understand→generate→verify→export。

契约（Yuna 总设计 4.3 + 接口约定 + 去编号裁决）：
- 每层只通过 out/<stage>/ 文件交接数据（红线：不许层间私下传数据）
- 目录：out/input、out/segment、out/transcribe、out/understand、out/generate、
  out/export、out/verify；学习包主文件 out/notes.md、out/sources.json 在根
- 任何一层都可以单独跑（见 cli.py 子命令）
- 验证门是独立进程（`python -m lecturekit.verify out/`），编排器调它、看退出码，
  不通过不许交付（护城河绕不过去）
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import segment, transcribe, understand, generate, export

STAGES = ("segment", "transcribe", "understand", "generate", "export", "verify")
INPUT_DIR = "input"

# M2 五件套（--out 根目录的学习包文件）
PACKAGE_FILES = ("notes.md", "deck.apkg", "quiz.md", "sources.json", "verify_report.json")


class VerifyGateError(RuntimeError):
    """验证门不通过：学习包不许交付。"""


def reset(out_dir: Path) -> None:
    """清空中间产物，保证重跑干净。"""
    for stage in STAGES:
        shutil.rmtree(out_dir / stage, ignore_errors=True)
    shutil.rmtree(out_dir / INPUT_DIR, ignore_errors=True)
    for f in ("notes.md", "sources.json", "verify_report.json",
              "deck.apkg", "quiz.md"):
        (out_dir / f).unlink(missing_ok=True)


def run_verify_gate(out_dir: Path) -> None:
    """独立进程跑验证门，退出码非 0 抛 VerifyGateError。"""
    proc = subprocess.run(
        [sys.executable, "-m", "lecturekit.verify", str(out_dir)],
        capture_output=True, text=True,
    )
    for line in proc.stdout.strip().splitlines():
        print(line)
    if proc.returncode != 0:
        for line in proc.stderr.strip().splitlines():
            print(line, file=sys.stderr)
        raise VerifyGateError(
            f"验证门不通过（退出码 {proc.returncode}），学习包不许交付；"
            f"详情见 {out_dir / 'verify' / 'verify_report.json'}")


def assemble(out_dir: Path) -> list[Path]:
    """M2 组装：把五件套归位到 --out 根目录。

    分工（AWS/引擎）：export.py 只负责产出 out/export/ 三件
    （deck.apkg、quiz.md、sources.json）；本函数负责 run 侧组装——
    把五件套（notes.md、deck.apkg、quiz.md、sources.json、verify_report.json）
    全部放到学习包根目录。

    容错：export 三件未产出（AWS 交付前）时告警不失败，保证 M1 路径可用；
    AWS 交付后 export 会产出三件，组装即完整。
    """
    out_dir = Path(out_dir)
    placed: list[Path] = []

    # notes.md / sources.json：验证门已写到根目录
    for name in ("notes.md", "sources.json"):
        p = out_dir / name
        if p.exists():
            placed.append(p)

    # export 三件：out/export/ → 根目录
    export_dir = out_dir / "export"
    missing: list[str] = []
    for name in ("deck.apkg", "quiz.md"):
        src = export_dir / name
        dst = out_dir / name
        if src.exists():
            shutil.copy2(src, dst)
            placed.append(dst)
        else:
            missing.append(name)
    # 注意：sources.json 不从 export/ 拷贝到根——两个文件语义不同：
    #   out/sources.json（根）= 验证门权威来源（kept 条目，稳定 id，export 的输入契约）
    #   out/export/sources.json = 导出层溯源总表（每卡/每题一条，card-xxx id）
    # 根目录以验证门版为准（验收自洽：sources ids == kept_ids）；
    # 导出层溯源总表留在 out/export/，是否在包内另立文件名待 Yuna 定。

    # verify_report.json：out/verify/ → 根目录
    vr_src = out_dir / "verify" / "verify_report.json"
    if vr_src.exists():
        shutil.copy2(vr_src, out_dir / "verify_report.json")
        placed.append(out_dir / "verify_report.json")
    else:
        missing.append("verify_report.json")

    if missing:
        print(f"[pipeline] ⚠ 学习包缺件（export 层未产出？）：{', '.join(missing)}")
    else:
        print(f"[pipeline] 五件套已组装：{', '.join(PACKAGE_FILES)}")
    return placed


def run_pipeline(source: Path, out_dir: Path,
                 glossary: Path | None = None) -> Path:
    """source: 原始录音；返回学习包 notes.md 路径。"""
    t0 = time.monotonic()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # input：原始录音统一放 out/input/（第 1 层输入）
    input_dir = out_dir / INPUT_DIR
    input_dir.mkdir(parents=True, exist_ok=True)
    dst = input_dir / source.name
    shutil.copy2(source, dst)

    # 1 segment
    manifest = segment.segment(input_dir, out_dir / "segment")
    n_seg = len(json.loads(manifest.read_text())["segments"])
    print(f"[pipeline] segment：{n_seg} 段（含 5s 重叠）")

    # 2 transcribe（含繁转简 + 术语表纠正）
    transcribe.transcribe(out_dir / "segment", out_dir / "transcribe", glossary)

    # 3 understand（术语表透传：模型输出按 canonical 归一大小写）
    terms = transcribe.load_glossary(glossary)
    understand.understand(out_dir / "transcribe", out_dir / "understand",
                         terms=terms)

    # 4 generate
    generate.generate(out_dir / "understand", out_dir / "generate")

    # 5 verify（独立进程，退出码把关）
    run_verify_gate(out_dir)

    # 6 export（AWS 模块：out/export/ 三件）+ 组装五件套
    export.export(out_dir)
    package = assemble(out_dir)
    elapsed = time.monotonic() - t0
    print(f"[pipeline] 完成，总耗时 {elapsed:.0f}s → {len(package)} 件学习包文件")
    return out_dir / "notes.md"
