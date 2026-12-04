"""第 2 层 转写：faster-whisper（本地 CPU，词级时间戳）+ 繁转简 + 术语表纠正。

输入: out/segment/segment_NNN.wav + manifest.json
输出: out/transcribe/segment_NNN.json + transcript_report.json

契约（Yuna 裁决）：
- 术语表：UTF-8 txt、一行一词（标准词形）；默认 glossary.txt，可用参数指定；可选
- 纠正手段：initial_prompt 偏置 + 转写后精确替换，每次替换记入转写报告
- 繁转简：OpenCC t2s，转写后先转简体、再跑术语表纠正
"""

from __future__ import annotations

import json
import re
from pathlib import Path

MODEL_SIZE = "small"  # 契约：base/small 档，CPU 可跑
COMPUTE_TYPE = "int8"
DEFAULT_LANGUAGE = "zh"

_LATIN_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9+#._-]*")


class TranscribeError(RuntimeError):
    pass


# ---------------------------------------------------------------- 术语表

def load_glossary(path: Path | None) -> list[tuple[str, str]]:
    """UTF-8 txt，一行一词；# 开头为注释；空/缺文件返回 [].

    两种写法（一行一个）：
      标准词形                → ("API", "API")，靠 initial_prompt + 模糊纠正
      错形 => 标准词形        → ("Silence Satellite", "silencedetect")，精确替换
    """
    if path is None or not Path(path).is_file():
        return []
    terms: list[tuple[str, str]] = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=>" in line:
            wrong, right = (s.strip() for s in line.split("=>", 1))
            if wrong and right:
                terms.append((wrong, right))
        else:
            terms.append((line, line))
    return terms


def _levenshtein(a: str, b: str) -> int:
    if abs(len(a) - len(b)) > 2:
        return 99
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def _is_latin(term: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9+#._\- ]+", term))


def _correct_terms(text: str, terms: list[tuple[str, str]]) -> tuple[str, list[dict]]:
    """精确/近似替换为标准词形，返回 (新文本, 替换记录)。"""
    corrections: list[dict] = []

    # 1) 显式别名（错形 => 标准词形）：字面精确替换，先于一切模糊规则
    for wrong, right in terms:
        if wrong == right:
            continue
        pattern = re.compile(re.escape(wrong), re.IGNORECASE if _is_latin(wrong) else 0)
        for m in list(pattern.finditer(text)):
            corrections.append({"from": m.group(0), "to": right, "method": "alias"})
        text = pattern.sub(right, text)

    # 2) 标准词形的模糊纠正
    for term in sorted({right for _, right in terms}, key=len, reverse=True):
        if _is_latin(term):
            # 大小写归一 + 近似拼写（编辑距离 ≤ 2 且长度 ≥ 5）
            for m in list(_LATIN_TOKEN_RE.finditer(text)):
                tok = m.group(0)
                if tok == term:
                    continue
                same = tok.lower() == term.lower()
                close = (len(term) >= 5 and abs(len(tok) - len(term)) <= 2
                         and _levenshtein(tok.lower(), term.lower()) <= 2)
                if same or close:
                    corrections.append({"from": tok, "to": term, "method": "latin"})
                    text = text.replace(tok, term)
        else:
            # CJK：等长滑窗 + 恰好 1 字差异（保守，避免误伤正常语句）
            # 护栏：仅 ≥3 字词、窗口必须全汉字（防「契约」误配「约束」、「验证，」误配「验证门」）
            if len(term) < 3 or not all("\u4e00" <= ch <= "\u9fff" for ch in term):
                continue
            n = len(term)
            i = 0
            while i <= len(text) - n:
                window = text[i:i + n]
                if window == term:
                    i += n  # 已是正确词形，跳过整词
                    continue
                if not all("\u4e00" <= ch <= "\u9fff" for ch in window):
                    i += 1
                    continue
                diffs = sum(1 for a, b in zip(window, term) if a != b)
                if diffs == 1:
                    corrections.append({"from": window, "to": term, "method": "cjk"})
                    text = text[:i] + term + text[i + n:]
                    i += n
                else:
                    i += 1
    return text, corrections


def _t2s(text: str) -> str:
    """繁体 → 简体。OpenCC 缺失时原样返回（不阻塞流水线）。"""
    try:
        from opencc import OpenCC  # noqa: PLC0415
    except ImportError:
        return text
    return OpenCC("t2s").convert(text)


_SPELLED_ACRONYM_RE = re.compile(
    r"(?<![A-Za-z])([A-Z])(?:[、，,\s]\s?([A-Z])){1,4}(?![A-Za-z])")


def _merge_spelled_acronyms(text: str) -> str:
    """把逐字母读出的缩写合并：`A、P、I` → `API`（whisper 对缩写逐字母识别的常见病）。"""
    def _join(m: re.Match) -> str:
        letters = re.findall(r"[A-Z]", m.group(0))
        return "".join(letters)
    return _SPELLED_ACRONYM_RE.sub(_join, text)


# ---------------------------------------------------------------- 转写

def _load_model():
    """加载 faster-whisper 模型。

    DoD 8（离线可跑）：HF_HUB_OFFLINE 是导入期常量，必须在 import 前决定。
    因此先探测本地缓存——命中就直接离线加载，不碰网络。
    """
    import os  # noqa: PLC0415

    cache = (Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface"))
             / "hub" / f"models--Systran--faster-whisper-{MODEL_SIZE}")
    if any(cache.glob("snapshots/*/model.bin")):
        os.environ["HF_HUB_OFFLINE"] = "1"
        print(f"[transcribe] 本地缓存命中，离线加载 {MODEL_SIZE}")

    try:
        from faster_whisper import WhisperModel  # noqa: PLC0415
    except ImportError as e:
        raise TranscribeError(
            "faster-whisper 未安装：pip install faster-whisper"
        ) from e

    return WhisperModel(MODEL_SIZE, device="cpu", compute_type=COMPUTE_TYPE)


def transcribe(input_dir: Path, output_dir: Path,
               glossary: Path | None = None) -> list[Path]:
    """转写 out/segment/ → out/transcribe/。返回写的 segment JSON 列表。"""
    manifest_path = input_dir / "manifest.json"
    if not manifest_path.exists():
        raise TranscribeError(f"缺 manifest.json: {manifest_path}")
    manifest = json.loads(manifest_path.read_text())

    terms = load_glossary(glossary)
    standards = sorted({right for _, right in terms})
    n_alias = sum(1 for wrong, right in terms if wrong != right)
    print(f"[transcribe] 术语表: {len(terms)} 词（其中 {n_alias} 条别名）"
          if terms else "[transcribe] 未提供术语表")

    output_dir.mkdir(parents=True, exist_ok=True)
    print(f"[transcribe] 模型 {MODEL_SIZE} ({COMPUTE_TYPE}) 加载中…")
    model = _load_model()

    # 术语 + 简体中文提示，双管齐下偏置解码
    initial_prompt = None
    if standards:
        initial_prompt = "以下是中文课堂录音，请使用简体中文转写。术语：" + "、".join(standards)
    else:
        initial_prompt = "以下是中文课堂录音，请使用简体中文转写。"

    written: list[Path] = []
    all_corrections: dict[str, list[dict]] = {}

    for seg in manifest["segments"]:
        wav = input_dir / seg["file"]
        if not wav.exists():
            raise TranscribeError(f"切分产物缺失: {wav}")
        segments, info = model.transcribe(
            str(wav),
            language=DEFAULT_LANGUAGE,
            word_timestamps=True,
            vad_filter=True,
            initial_prompt=initial_prompt,
        )
        words: list[dict] = []
        raw_text_parts: list[str] = []
        for s in segments:
            raw_text_parts.append(s.text)
            for w in (s.words or []):
                words.append({"text": w.word.strip(),
                              "start": round(w.start, 3),
                              "end": round(w.end, 3)})

        raw_text = "".join(raw_text_parts).strip()
        # 1) 繁转简  2) 缩写合并（A、P、I→API）  3) 术语表纠正
        simplified = _t2s(raw_text)
        merged = _merge_spelled_acronyms(simplified)
        corrected, corrections = _correct_terms(merged, terms)
        all_corrections[f"segment_{seg['index']:03d}"] = corrections

        # 词级文本同步繁转简（术语多为跨词 CJK，词级不动，避免时间戳错位）
        for w in words:
            w["text"] = _t2s(w["text"])
        # 拉丁术语在词级可安全替换（含显式别名的拉丁错形）
        for w in words:
            if _is_latin(w["text"]):
                for wrong, right in terms:
                    if _is_latin(wrong) and w["text"].lower() == wrong.lower():
                        w["text"] = right

        doc = {
            "version": 1,
            "segment_index": seg["index"],
            "source_segment": seg["file"],
            "language": info.language,
            "text": corrected,
            "words": words,
            "corrections": corrections,
        }
        out_path = output_dir / f"segment_{seg['index']:03d}.json"
        out_path.write_text(json.dumps(doc, ensure_ascii=False, indent=2))
        written.append(out_path)
        print(f"[transcribe] segment {seg['index']}: {len(words)} 词, "
              f"{len(corrected)} 字, {len(corrections)} 处术语纠正 → {out_path.name}")

    # 转写报告：每次替换的明细（Yuna 契约）
    report = {
        "version": 1,
        "model": MODEL_SIZE,
        "glossary": str(glossary) if glossary else None,
        "glossary_terms": len(terms),
        "segments": len(written),
        "total_corrections": sum(len(v) for v in all_corrections.values()),
        "corrections": all_corrections,
    }
    (output_dir / "transcript_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2))
    print(f"[transcribe] 转写报告: {report['total_corrections']} 处替换 → transcript_report.json")

    return written
