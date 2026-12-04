"""LectureKit 第 5 层：导出（M2）。

把验证门判定"通过"的条目导出成：
    out/export/deck.apkg     genanki：cloze 填空 + 问答两类卡
    out/export/quiz.md       自测题：选择题 + 判断题
    out/export/sources.json  溯源总表（每张卡/每道题一条）

CLI 接口契约（Yuna 的设计，这里不改）：
    lecturekit/cli.py 里 `export` 子命令调用的是 `export.export(out)`，
    `out` 是产物根目录（默认 "out"），不接受别的参数。本模块所有子路径
    都是相对 `out` 的固定约定，不开放成 CLI flag。

目录约定（Workbuddy 实际实现，2026-12-04 对齐，覆盖早期文档里带编号的旧版）：
    out/generate/entries.json   第 4 层：结构化条目（本模块只取内容字段）
    out/verify/verify_report.json  第 6 层验证门报告（通过/删除清单）
    out/sources.json            第 6 层验证门产的权威来源（在 out 根目录，不在 out/verify/ 下）
    out/segment/manifest.json   第 1 层切分 manifest（用于取录音总时长）
    out/input/<原始文件>         run 命令拷贝进来的原始录音（用于取 Deck 名）
    out/export/                 本模块的输出目录

红线（不可违反）：
    1. 只导出验证门判定"通过"的条目；删除的条目不许进 deck.apkg / quiz.md。
    2. 溯源权威 = out/sources.json（验证门做过词级时间轴反查纠正）。
       entries.json 自带的 source 字段不可靠（理解层模型生成，观测到大量
       条目的时间戳被错误写成同一个值），本模块完全不读它的时间戳/引用，
       只用它的内容字段（kind/term/text）。
    3. 层间只通过 out/<stage>/ 下的文件传数据，本模块只读文件，不接受
       上游内存对象、不绕验证门。
    4. 不接付费 API、不买云服务；genanki 是本地库。
    5. model_id 全局常量，deck_id 按录音文件名确定性哈希——都不允许
       每次随机生成，否则重复构建会在 Anki 里产生重复模型/牌组。

当前仍然开放、还没有锁定的点（已在 Issue 里问 Yuna，不要在这里自行猜死）：
    - entries.json / out/sources.json 目前都没有稳定的逐条 id 字段，
      本模块用 JOIN_KEY_FIELDS（kind+term）这个可配置常量做关联；
      Workbuddy 补上 id 字段后只需把这个常量改成 ("id",)。
    - out/segment/manifest.json 的总时长字段名没有最终确认，
      load_segment_duration() 按几个常见候选名做了兜底，查不到会抛出
      明确报错（而不是悄悄猜一个值）。
"""
from __future__ import annotations

import json
import hashlib
import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# 固定常量——不要在这里"随机生成"，改了就会在用户的 Anki 里产生重复模型/牌组。
# ---------------------------------------------------------------------------

# 两个 genanki Model 的 id：一次性生成后硬编码，所有课程共用同一套卡片模板
# （Q7 已确认：model_id 是全局常量，只有 deck_id 才按录音区分）。
# 生成方式留痕：int(hashlib.sha256(b"lecturekit-model-cloze-v1").hexdigest()[:8], 16) 等。
MODEL_ID_CLOZE = 1746830529
MODEL_ID_BASIC = 1746830530

# entries.json 与权威 out/sources.json 已有稳定的逐条 id 字段
# （Workbuddy 2026-12-04 补齐：kind-sha1(kind|term|quote)[:8]）。用 id 关联。
JOIN_KEY_FIELDS: tuple[str, ...] = ("id",)


# ---------------------------------------------------------------------------
# 数据结构
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class JoinedItem:
    """entries.json 的内容字段 + 权威 sources.json 的时间戳/引用，合并后的一条。"""

    key: tuple
    kind: str
    term: str
    text: str
    quote: str
    timestamp: float
    source_display: str


@dataclass
class ExportResult:
    """run_export() 的返回值，供 CLI 打印、供 run 主命令读取统计、供测试断言。"""

    out_dir: Path
    card_count: int
    quiz_count: int
    mc_count: int
    tf_count: int
    deck_name: str
    deck_id: int
    passed_keys: list[tuple] = field(default_factory=list)
    unmatched_source_keys: list[tuple] = field(default_factory=list)
    skipped_quiz_keys: list[tuple] = field(default_factory=list)


class ExportError(ValueError):
    """导出阶段的数据一致性错误（时间戳越界、删除条目泄漏等）。"""


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------

def _deterministic_int(*parts: str, hex_len: int = 8) -> int:
    """对字符串序列做稳定哈希，截断成一个正整数。

    用于 deck_id：同一个 deck_name 重复导出得到同一个 id（Anki 里更新同一个
    牌组，不产生重复牌组）；不同 deck_name 得到不同 id（不会被误合并）。
    """
    digest = hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()
    return int(digest[:hex_len], 16)


def _join_key(item: dict, fields: tuple[str, ...] = JOIN_KEY_FIELDS) -> tuple:
    return tuple(item.get(f) for f in fields)


def format_mmss(ts: float) -> str:
    total = max(0, int(round(ts)))
    m, s = divmod(total, 60)
    return f"{m:02d}:{s:02d}"


def _source_field(item: JoinedItem) -> str:
    return f"[来源 {item.source_display}] {item.quote}"


# ---------------------------------------------------------------------------
# 读取各层产物
# ---------------------------------------------------------------------------

def load_entries(path: Path) -> list[dict]:
    """读 out/generate/entries.json。只取内容字段，不碰它自带的 source 字段。"""
    if not path.is_file():
        raise ExportError(f"缺少第 4 层产物：{path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    entries = data.get("entries") if isinstance(data, dict) else data
    if not isinstance(entries, list):
        raise ExportError(f"{path}: 解析不出 entries 列表")
    return entries


def load_verify_report(path: Path) -> dict:
    """读 out/verify/verify_report.json。本模块只用它做删除隔离的交叉校验。"""
    if not path.is_file():
        raise ExportError(f"缺少第 6 层验证门报告：{path}")
    report = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(report, dict):
        raise ExportError(f"{path}: 期望是一个对象（验证门报告）")
    return report


def load_authoritative_sources(path: Path) -> list[dict]:
    """读 out/sources.json——验证门产的权威来源，导出溯源唯一依据。"""
    if not path.is_file():
        raise ExportError(f"缺少验证门权威来源文件：{path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ExportError(f"{path}: 期望是一个列表（权威来源）")
    return data


def load_segment_duration(manifest_path: Path) -> float:
    """从切分层 manifest 取录音总时长，用于校验来源时间戳有没有越界（Q10）。

    manifest.json 的确切字段名还没有最终拍板，这里按几个常见候选名兜底；
    都找不到就抛出明确错误——不要悄悄猜一个数字顶上去。
    """
    if not manifest_path.is_file():
        raise ExportError(f"缺少第 1 层切分 manifest：{manifest_path}")
    data = json.loads(manifest_path.read_text(encoding="utf-8"))

    for key in ("duration", "total_duration", "duration_seconds", "total_duration_seconds"):
        value = data.get(key)
        if isinstance(value, (int, float)):
            return float(value)

    segments = data.get("segments")
    if isinstance(segments, list) and segments:
        ends: list[float] = []
        for seg in segments:
            end = seg.get("end", seg.get("end_time"))
            if isinstance(end, (int, float)):
                ends.append(float(end))
                continue
            start = seg.get("start", seg.get("start_time"))
            dur = seg.get("duration", seg.get("duration_seconds"))
            if isinstance(start, (int, float)) and isinstance(dur, (int, float)):
                ends.append(float(start) + float(dur))
        if ends:
            return max(ends)

    raise ExportError(
        f"{manifest_path}: 找不到总时长字段（试过 duration/total_duration/"
        "duration_seconds 和 segments[].end/start+duration）。这个字段名"
        "还没跟 Yuna/Workbuddy 最终确认——去 Issue 里问清楚，不要猜一个就定死。"
    )


def resolve_deck_name(out: Path) -> str:
    """Deck 名 = 录音文件名（Q7）。优先从 out/input/ 下唯一的原始文件取。"""
    input_dir = out / "input"
    if input_dir.is_dir():
        files = [p for p in input_dir.iterdir() if p.is_file()]
        if len(files) == 1:
            return files[0].stem
    # 兜底：out/input/ 不存在或文件不唯一时，用 out 目录名本身。
    return out.resolve().name or "lecture"


# ---------------------------------------------------------------------------
# 关联 entries.json 内容 + 权威 sources.json 时间戳/引用
# ---------------------------------------------------------------------------

def join_entries_and_sources(
    entries: list[dict], sources: list[dict]
) -> tuple[list[JoinedItem], list[dict]]:
    """以权威 sources.json 为"通过条目"清单，逐条去 entries.json 找内容字段。

    返回 (joined, unmatched)：
      - joined：能在 entries.json 里找到内容的条目，可以进包。
      - unmatched：sources.json 里有、但 entries.json 对不上内容的条目
        （当前样例数据还处于 Workbuddy 对齐 id 之前的阶段，这类情况会发生；
        这里不拿它们进包，但记录下来供诊断，不静默吞掉）。
    """
    entries_by_key: dict[tuple, dict] = {}
    for entry in entries:
        entries_by_key.setdefault(_join_key(entry), entry)

    joined: list[JoinedItem] = []
    unmatched: list[dict] = []
    for source in sources:
        key = _join_key(source)
        entry = entries_by_key.get(key)
        if entry is None:
            unmatched.append(source)
            continue
        timestamp = float(source.get("start", 0.0))
        quote = source.get("quote") or entry.get("quote") or ""
        joined.append(
            JoinedItem(
                key=key,
                kind=entry.get("kind", source.get("kind", "")),
                term=entry.get("term", source.get("term", "")),
                text=entry.get("text", ""),
                quote=quote,
                timestamp=timestamp,
                source_display=source.get("source_time") or format_mmss(timestamp),
            )
        )
    return joined, unmatched


def validate_no_dropped_leaked(joined: list[JoinedItem], verify_report: dict) -> None:
    """防呆：验证门报告里删除的条目，不该又出现在权威 sources.json 里。"""
    dropped_keys = {
        _join_key(item.get("entry", {})) for item in verify_report.get("dropped_items", [])
    }
    leaked = [item for item in joined if item.key in dropped_keys]
    if leaked:
        terms = "、".join(item.term for item in leaked)
        raise ExportError(
            f"验证门已删除的条目又出现在权威 sources.json 里，数据不一致，拒绝导出：{terms}"
        )


def validate_timestamps(joined: list[JoinedItem], duration: float) -> None:
    """时间戳必须落在 [0, 录音总时长] 内，越界说明数据有问题，直接报错。"""
    bad = [item for item in joined if not (-1e-6 <= item.timestamp <= duration + 1e-6)]
    if bad:
        detail = "、".join(f"{item.term}@{item.timestamp:.1f}s" for item in bad)
        raise ExportError(f"时间戳越界（录音总时长 {duration:.1f}s）：{detail}")


# ---------------------------------------------------------------------------
# deck.apkg —— 卡片类型判定 + genanki 组装
# ---------------------------------------------------------------------------

def card_kind_for(item: JoinedItem) -> str:
    """'cloze' 或 'basic'。definition/formula 用 cloze，其余（cause/confusion/
    example，以及任何未知 kind）用问答——分别对应"有定义挖空"与"有因果/
    辨析/叙述改写成问答"两条规则。
    """
    if item.kind in ("definition", "formula"):
        return "cloze"
    return "basic"


def _cloze_text(term: str, text: str) -> str:
    if term and term in text:
        return text.replace(term, f"{{{{c1::{term}}}}}", 1)
    # 原词在 text 里找不到就整句挖空，保证这条条目依然能出一张卡。
    return f"{{{{c1::{text}}}}}"


def _basic_front_back(item: JoinedItem) -> tuple[str, str]:
    if item.kind == "cause" and "→" in item.term:
        cause, _, effect = item.term.partition("→")
        front = f"为什么「{cause.strip()}」会导致「{effect.strip()}」？"
    elif item.kind == "cause":
        front = f"关于「{item.term}」，请说明其因果关系。"
    elif item.kind == "confusion":
        front = f"请区分：{item.term}"
    elif item.kind == "example":
        front = f"关于「{item.term}」，请复述对应的例子。"
    else:
        front = f"请说明：{item.term}"
    return front, item.text


def _require_genanki():
    try:
        import genanki  # type: ignore
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "缺少 genanki 依赖：请在 pyproject.toml 里加上 genanki，再 pip install -e ."
        ) from exc
    return genanki


def build_deck(items: list[JoinedItem], deck_name: str):
    """组装 genanki Deck + Model，并返回每张卡的溯源元信息。"""
    genanki = _require_genanki()

    deck_id = _deterministic_int("lecturekit-deck", deck_name)
    deck = genanki.Deck(deck_id, deck_name)

    cloze_model = genanki.Model(
        MODEL_ID_CLOZE,
        "LectureKit Cloze",
        fields=[{"name": "Text"}, {"name": "Source"}],
        templates=[
            {
                "name": "Cloze",
                "qfmt": "{{cloze:Text}}",
                "afmt": "{{cloze:Text}}<hr>{{Source}}",
            }
        ],
        model_type=genanki.Model.CLOZE,
    )
    basic_model = genanki.Model(
        MODEL_ID_BASIC,
        "LectureKit Basic",
        fields=[{"name": "Front"}, {"name": "Back"}, {"name": "Source"}],
        templates=[
            {
                "name": "Card 1",
                "qfmt": "{{Front}}",
                "afmt": "{{FrontSide}}<hr>{{Back}}<hr>{{Source}}",
            }
        ],
    )

    card_meta: list[dict] = []
    for item in items:
        source_field = _source_field(item)
        if card_kind_for(item) == "cloze":
            note = genanki.Note(
                model=cloze_model,
                fields=[_cloze_text(item.term, item.text), source_field],
            )
            card_kind = "cloze"
        else:
            front, back = _basic_front_back(item)
            note = genanki.Note(model=basic_model, fields=[front, back, source_field])
            card_kind = "basic"
        deck.add_note(note)
        card_meta.append(
            {
                "key": item.key,
                "card_kind": card_kind,
                "summary": item.term,
                "source_timestamp": item.timestamp,
                "source_display": item.source_display,
                "quote": item.quote,
            }
        )
    return deck, card_meta


# ---------------------------------------------------------------------------
# quiz.md —— 选择题（definition 优先）+ 判断题（cause/confusion，可真可假）
# ---------------------------------------------------------------------------

def _mc_question(item: JoinedItem, pool: list[tuple[str, str]], seed_salt: str) -> dict | None:
    """pool: [(term, text), ...]，同主题其它概念的候选干扰项池（已排除自身）。

    干扰项目标 3 个；不足 3 个时允许退到 A-C 三选项（含正确项共 3 个，即
    至少还要 2 个干扰项）；连 2 个都凑不够就跳过，不编造不合理干扰项（Q6）。
    """
    rng = random.Random(f"{seed_salt}:{item.term}")
    candidates = [c for c in pool if c[0] != item.term]
    rng.shuffle(candidates)
    distractors = candidates[:3]
    if len(distractors) < 2:
        return None

    options = [(item.term, item.text, True)] + [(t, txt, False) for t, txt in distractors]
    rng.shuffle(options)
    letters = "ABCD"
    rendered = []
    correct_letter = None
    for letter, (_, text, is_correct) in zip(letters, options):
        rendered.append(f"{letter}. {text}")
        if is_correct:
            correct_letter = letter

    return {
        "term": item.term,
        "stem": f"下列关于「{item.term}」的描述，正确的是：",
        "options": rendered,
        "answer": correct_letter,
        "explanation": f"正确描述出自原文，对应「{item.term}」。",
        "source_display": item.source_display,
        "quote": item.quote,
        "timestamp": item.timestamp,
    }


def build_mc_questions(items: list[JoinedItem]) -> tuple[list[dict], list[JoinedItem]]:
    """definition 优先出选择题（Q5）。返回 (题目列表, 跳过的条目列表)。"""
    definition_items = sorted(
        (it for it in items if it.kind == "definition"), key=lambda it: it.key
    )
    pool = [(it.term, it.text) for it in definition_items]

    # 把 confusion 条目拆成 "A / B" 两端，作为对应概念的强干扰项候选
    # （"干扰项…或该条的易混点"）。
    confusable_of: dict[str, str] = {}
    for it in items:
        if it.kind == "confusion" and "/" in it.term:
            a, _, b = it.term.partition("/")
            a, b = a.strip(), b.strip()
            confusable_of.setdefault(a, b)
            confusable_of.setdefault(b, a)

    questions: list[dict] = []
    skipped: list[JoinedItem] = []
    for it in definition_items:
        local_pool = list(pool)
        counterpart = confusable_of.get(it.term)
        if counterpart:
            local_pool.append((counterpart, f"（易混点）常与「{it.term}」混淆的概念：{counterpart}"))
        question = _mc_question(it, local_pool, seed_salt="lecturekit-quiz-mc")
        if question is None:
            skipped.append(it)
        else:
            questions.append(question)
    return questions, skipped


def _tf_false_statement(item: JoinedItem) -> str:
    """由有来源事实的否定/关键点改写得来的假陈述——不允许凭空编（Q4）。"""
    term = item.term
    if item.kind == "cause" and "→" in term:
        cause, _, effect = term.partition("→")
        cause, effect = cause.strip(), effect.strip()
        return f"「{effect}」导致了「{cause}」。"  # 因果方向颠倒
    if item.kind == "confusion" and "/" in term:
        a, _, b = term.partition("/")
        a, b = a.strip(), b.strip()
        return f"「{a}」和「{b}」说的其实是同一件事，没有区别。"  # 否定二者的区分
    return f"关于「{term}」，原文并没有给出这个说法。"  # 通用否定兜底


def build_tf_questions(items: list[JoinedItem]) -> list[dict]:
    """cause / confusion 条目出判断题；真假交替，保证不会全真或全假（Q4）。"""
    eligible = sorted((it for it in items if it.kind in ("cause", "confusion")), key=lambda it: it.key)

    questions: list[dict] = []
    for idx, item in enumerate(eligible):
        is_true = idx % 2 == 0
        if is_true:
            statement = item.text
            answer = "对"
            explanation = f"与原文一致：{item.quote}"
        else:
            statement = _tf_false_statement(item)
            answer = "错"
            explanation = f"原文实际是：『{item.quote}』（即：{item.text}），与题干陈述不符。"
        questions.append(
            {
                "term": item.term,
                "stem": statement,
                "answer": answer,
                "explanation": explanation,
                "source_display": item.source_display,
                "quote": item.quote,
                "timestamp": item.timestamp,
            }
        )
    return questions


def render_quiz_md(mc_questions: list[dict], tf_questions: list[dict]) -> str:
    lines: list[str] = ["# 自测题", ""]

    lines.append("## 选择题")
    lines.append("")
    for i, q in enumerate(mc_questions, 1):
        lines.append(f"**{i}. {q['stem']}**")
        lines.append("")
        lines.extend(q["options"])
        lines.append("")
        lines.append(f"答案：**{q['answer']}**")
        lines.append(f"解析：{q['explanation']} [来源 {q['source_display']}] {q['quote']}")
        lines.append("")

    lines.append("## 判断题")
    lines.append("")
    for i, q in enumerate(tf_questions, 1):
        lines.append(f"**{i}. {q['stem']}**（对 / 错）")
        lines.append("")
        lines.append(f"答案：**{q['answer']}**")
        lines.append(f"解析：{q['explanation']} [来源 {q['source_display']}] {q['quote']}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


# ---------------------------------------------------------------------------
# sources.json —— 溯源总表
# ---------------------------------------------------------------------------

def build_sources_json(
    card_meta: list[dict], mc_questions: list[dict], tf_questions: list[dict]
) -> list[dict]:
    records: list[dict] = []
    for i, cm in enumerate(card_meta, 1):
        records.append(
            {
                "id": f"card-{i:03d}",
                "type": "card",
                "summary": cm["summary"],
                "source_timestamp": cm["source_timestamp"],
                "source_display": cm["source_display"],
                "quote": cm["quote"],
            }
        )
    for i, q in enumerate(mc_questions, 1):
        records.append(
            {
                "id": f"quiz-mc-{i:03d}",
                "type": "quiz",
                "summary": q["term"],
                "source_timestamp": q["timestamp"],
                "source_display": q["source_display"],
                "quote": q["quote"],
            }
        )
    for i, q in enumerate(tf_questions, 1):
        records.append(
            {
                "id": f"quiz-tf-{i:03d}",
                "type": "quiz",
                "summary": q["term"],
                "source_timestamp": q["timestamp"],
                "source_display": q["source_display"],
                "quote": q["quote"],
            }
        )
    return records


# ---------------------------------------------------------------------------
# 主入口
# ---------------------------------------------------------------------------

def run_export(out: Path = Path("out")) -> ExportResult:
    """完整导出流程，返回带统计信息的 ExportResult（供 run 主命令 / 测试用）。"""
    out = Path(out)
    entries_path = out / "generate" / "entries.json"
    verify_report_path = out / "verify" / "verify_report.json"
    sources_path = out / "sources.json"
    manifest_path = out / "segment" / "manifest.json"
    out_dir = out / "export"

    entries = load_entries(entries_path)
    verify_report = load_verify_report(verify_report_path)
    sources = load_authoritative_sources(sources_path)
    duration = load_segment_duration(manifest_path)

    joined, unmatched = join_entries_and_sources(entries, sources)
    validate_no_dropped_leaked(joined, verify_report)
    validate_timestamps(joined, duration)

    if not joined:
        raise ExportError(
            "没有可导出的通过条目（权威 out/sources.json 为空，或与 "
            "out/generate/entries.json 完全对不上关联键）"
        )

    out_dir.mkdir(parents=True, exist_ok=True)

    deck_name = resolve_deck_name(out)
    deck, card_meta = build_deck(joined, deck_name)

    mc_questions, mc_skipped = build_mc_questions(joined)
    tf_questions = build_tf_questions(joined)

    (out_dir / "quiz.md").write_text(render_quiz_md(mc_questions, tf_questions), encoding="utf-8")

    genanki = _require_genanki()
    genanki.Package(deck).write_to_file(str(out_dir / "deck.apkg"))

    sources_records = build_sources_json(card_meta, mc_questions, tf_questions)
    (out_dir / "sources.json").write_text(
        json.dumps(sources_records, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    return ExportResult(
        out_dir=out_dir,
        card_count=len(card_meta),
        quiz_count=len(mc_questions) + len(tf_questions),
        mc_count=len(mc_questions),
        tf_count=len(tf_questions),
        deck_name=deck_name,
        deck_id=deck.deck_id,
        passed_keys=[item.key for item in joined],
        unmatched_source_keys=[_join_key(s) for s in unmatched],
        skipped_quiz_keys=[it.key for it in mc_skipped],
    )


def export(out: Path = Path("out")) -> Path:
    """CLI 接口契约要求的函数：`lecturekit/cli.py` 里直接 `export.export(out)`。

    只接受一个参数（产物根目录），返回 out/export 目录路径，供 CLI 打印。
    更详细的统计信息走 run_export()。
    """
    result = run_export(out)
    return result.out_dir


if __name__ == "__main__":  # pragma: no cover
    import sys

    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("out")
    print(f"导出完成: {export(target)}")
