"""第 1 层 采集/切分：FFmpeg 归一化 + 静音切段。

输入: out/input/<source>（原始录音）
输出: out/segment/segment_NNN.wav + manifest.json

契约（Yuna 总设计 4.1）：
- 归一化采样率/声道（16kHz 单声道 PCM）
- 按静音切段，每段 ≤ 3 分钟
- 段与段保留 5 秒重叠（防切断句子）
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

MAX_SEGMENT_SECONDS = 180.0
OVERLAP_SECONDS = 5.0  # 契约：段间 5 秒重叠
SILENCE_THRESHOLD = "-30dB"  # TODO(Yuna): 灵敏度是否由契约指定？
SILENCE_MIN_DURATION = 0.6

_SILENCE_START_RE = re.compile(r"silence_start:\s*([-\d.]+)")
_SILENCE_END_RE = re.compile(r"silence_end:\s*([-\d.]+)|silence_duration:\s*([-\d.]+)")


class SegmentError(RuntimeError):
    pass


def _run_silencedetect(path: Path) -> list[tuple[float, float]]:
    """返回 [(silence_start, silence_end), ...]。"""
    cmd = [
        "ffmpeg", "-hide_banner", "-nostats",
        "-i", str(path),
        "-af", f"silencedetect=noise={SILENCE_THRESHOLD}:d={SILENCE_MIN_DURATION}",
        "-f", "null", "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0 and "silence" not in proc.stderr:
        raise SegmentError(f"ffmpeg silencedetect 失败: {proc.stderr[-500:]}")

    events: list[tuple[float, float]] = []
    cur_start: float | None = None
    for line in proc.stderr.splitlines():
        m = _SILENCE_START_RE.search(line)
        if m:
            cur_start = float(m.group(1))
            continue
        m = _SILENCE_END_RE.search(line)
        if m and cur_start is not None:
            end = float(m.group(1) or m.group(2))
            events.append((cur_start, end))
            cur_start = None
    return events


def _speech_segments(
    duration: float, silences: list[tuple[float, float]]
) -> list[tuple[float, float]]:
    """非静音区间。"""
    segs: list[tuple[float, float]] = []
    cursor = 0.0
    for s, e in silences:
        if s > cursor:
            segs.append((cursor, s))
        cursor = max(cursor, e)
    if cursor < duration:
        segs.append((cursor, duration))
    return [(max(0.0, a), b) for a, b in segs if b - a > 0.05]


def _cut_points(segs: list[tuple[float, float]]) -> list[float]:
    """把超长段切成间距 ≤ (MAX - OVERLAP) 的切点，保证加 5s 重叠后单段仍 ≤ 3 分钟。"""
    spacing = MAX_SEGMENT_SECONDS - OVERLAP_SECONDS
    cuts: list[float] = []
    for a, b in segs:
        if b - a <= spacing:
            cuts.extend([a, b])
            continue
        pos = a
        cuts.append(a)
        while pos < b - 0.5:
            nxt = min(pos + spacing, b)
            if nxt >= b:
                cuts.append(b)
                break
            cuts.append(nxt)
            pos = nxt
    return sorted(set(cuts))


def _segments_with_overlap(cuts: list[float]) -> list[tuple[float, float]]:
    """相邻切点成段；非首段起点回退 5 秒（重叠），保证句子不被切断。"""
    segs: list[tuple[float, float]] = []
    for i in range(len(cuts) - 1):
        a, b = cuts[i], cuts[i + 1]
        start = max(0.0, a - OVERLAP_SECONDS) if i > 0 else a
        segs.append((start, b))
    return segs


def segment(input_dir: Path, output_dir: Path) -> Path:
    """切分 out/input/ 音频 → out/segment/。返回 manifest.json 路径。"""
    sources = sorted(
        p for p in input_dir.iterdir()
        if p.is_file() and p.suffix.lower() in {".m4a", ".mp3", ".wav", ".aac", ".flac", ".ogg"}
    )
    if not sources:
        raise SegmentError(f"{input_dir} 下没有音频文件")

    manifest = {
        "version": 1,
        "max_segment_seconds": MAX_SEGMENT_SECONDS,
        "overlap_seconds": OVERLAP_SECONDS,
        "segments": [],
    }
    output_dir.mkdir(parents=True, exist_ok=True)

    for src in sources:
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(src)],
            capture_output=True, text=True,
        )
        try:
            duration = float(probe.stdout.strip())
        except ValueError:
            raise SegmentError(f"无法探测时长: {src.name}") from None

        silences = _run_silencedetect(src)
        segs = _speech_segments(duration, silences)
        cuts = _cut_points(segs)
        final_segs = _segments_with_overlap(cuts)

        for i, (a, b) in enumerate(final_segs):
            name = f"segment_{i:03d}.wav"
            dst = output_dir / name
            subprocess.run(
                ["ffmpeg", "-y", "-hide_banner", "-nostats", "-i", str(src),
                 "-ss", f"{a:.3f}", "-to", f"{b:.3f}",
                 "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(dst)],
                capture_output=True, text=True, check=True,
            )
            manifest["segments"].append({
                "index": i,
                "file": name,
                "source": src.name,
                "start": round(a, 3),
                "end": round(b, 3),
                "duration": round(b - a, 3),
            })

    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    return manifest_path
