"""第 3 层 理解：Ollama 本地小模型结构化抽取。

输入: out/transcribe/segment_NNN.json（全部）
输出: out/understand/understanding.json

契约（Yuna 总设计 4.1 第 3 层）：输出 JSON，不直接出自然语言——
概念清单、定义、因果、公式、例子、易混点。
纯本地推理（localhost:11434），不接付费 API。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL = "qwen3:4b"  # 契约：Gemma 3 / Qwen3 小档；TODO(Yuna): 默认模型是否指定？

SYSTEM_PROMPT = """你是课堂理解引擎。分析授课转写文本，输出结构化 JSON（只输出 JSON 本身，
不要 markdown 代码块、不要任何解释文字），格式：
{
  "concepts": ["概念1", "概念2"],
  "definitions": [
    {"term": "术语", "definition": "定义原文（尽量用转写里的原话）", "quote": "支撑该定义的转写原句", "start": 12.5}
  ],
  "causes": [
    {"effect": "结果", "cause": "原因", "quote": "支撑原句", "start": 30.0}
  ],
  "formulas": [
    {"name": "名称", "expression": "公式", "quote": "支撑原句", "start": 45.0}
  ],
  "examples": [
    {"example": "例子描述", "quote": "支撑原句", "start": 60.0}
  ],
  "confusions": [
    {"pair": ["易混点A", "易混点B"], "distinction": "区分说明", "quote": "支撑原句", "start": 75.0}
  ]
}
要求：
- 覆盖全部内容，不遗漏重要概念；quote 必须是转写文本的原句（用于溯源）
- start 是该条在整段录音中的起始秒数（把各段时间戳按段起点偏移后相加），数字
- 文本是中文，输出中文
"""


class UnderstandError(RuntimeError):
    pass


def _load_transcripts(input_dir: Path) -> list[dict]:
    docs = []
    for p in sorted(input_dir.glob("segment_*.json")):
        docs.append(json.loads(p.read_text()))
    if not docs:
        raise UnderstandError(f"{input_dir} 下没有转写 JSON")
    return docs


def _ollama_generate(prompt: str, *, timeout: int = 600) -> str:
    import urllib.request  # noqa: PLC0415

    payload = json.dumps({
        "model": MODEL,
        "prompt": prompt,
        "system": SYSTEM_PROMPT,
        "stream": False,
        "think": False,      # qwen3 reasoning 模型：关闭思考模式
        "format": "json",    # 强制 JSON 输出，降低解析失败率
        "options": {"temperature": 0.2, "num_predict": 4096},
    }).encode()
    req = urllib.request.Request(
        OLLAMA_URL, data=payload,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read())
        return body.get("response", "")
    except Exception as e:
        raise UnderstandError(
            f"Ollama 调用失败（{OLLAMA_URL}，确认 `ollama serve` 已启动且已 "
            f"`ollama pull {MODEL}`）：{e}"
        ) from e


def _parse_json_loose(text: str) -> dict:
    """模型输出偶发带代码块/前后缀，剥壳后解析。"""
    cleaned = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.S)
    if fence:
        cleaned = fence.group(1)
    cleaned = cleaned[cleaned.index("{"): cleaned.rindex("}") + 1]
    return json.loads(cleaned)


def _norm_str(text: str, terms: list[tuple[str, str]] | None) -> str:
    """按术语表 canonical 归一字符串（就地不可变，返回新串）。

    1) 显式别名替换（错形 => 标准词形）
    2) canonical 的小写形式 → canonical（如 int8量化 → Int8量化）
    """
    if not terms:
        return text
    for wrong, right in terms:
        if wrong != right and wrong in text:
            text = text.replace(wrong, right)
    for _wrong, right in terms:
        if right and right[0].isascii() and right[0].isupper():
            low = right.casefold()
            if low != right and low in text:
                text = text.replace(low, right)
    return text


def _normalize_terms(obj, terms: list[tuple[str, str]] | None):
    """递归归一 dict/list/str 中的术语大小写（返回新对象，不改原输入）。"""
    if not terms:
        return obj
    if isinstance(obj, str):
        return _norm_str(obj, terms)
    if isinstance(obj, dict):
        return {k: _normalize_terms(v, terms) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_normalize_terms(v, terms) for v in obj]
    return obj


def understand(input_dir: Path, output_dir: Path,
               terms: list[tuple[str, str]] | None = None) -> Path:
    """转写 JSON → 结构化理解 JSON。返回 out/understand/understanding.json 路径。

    terms：术语表（错形, 标准词形）二元组；用于把模型输出归一到 canonical 词形。
    """
    docs = _load_transcripts(input_dir)

    # 拼全文：每段前缀标注段号与段内时间轴，start 累计偏移（重叠段会重复，
    # 模型自行去重；时间戳以首次出现为准）
    parts = []
    offset = 0.0
    for d in docs:
        last = d["words"][-1]["end"] if d["words"] else 0
        parts.append(
            f"【第 {d['segment_index'] + 1} 段 | 段内时间轴 0–{last:.0f} 秒 | "
            f"整段录音累计偏移 {offset:.0f} 秒】\n{d['text']}"
        )
        if d["words"]:
            offset += d["words"][-1]["end"] - (5.0 if d["segment_index"] > 0 else 0)
    full_text = "\n\n".join(parts)

    raw = _ollama_generate(full_text)
    try:
        data = _parse_json_loose(raw)
    except (json.JSONDecodeError, ValueError) as e:
        raise UnderstandError(f"模型输出不是合法 JSON: {e}; 前 300 字符: {raw[:300]}") from e

    # 术语归一：模型输出按 canonical 统一大小写（notes 全文一致 + quote 对得上转写）
    if terms:
        data = _normalize_terms(data, terms)

    data.setdefault("version", 1)
    output_dir.mkdir(parents=True, exist_ok=True)
    out = output_dir / "understanding.json"
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2))
    n = sum(len(data.get(k, [])) for k in
            ("concepts", "definitions", "causes", "formulas", "examples", "confusions"))
    print(f"[understand] {len(data.get('concepts', []))} 概念 / {n} 条结构化条目 → {out.name}")
    return out
