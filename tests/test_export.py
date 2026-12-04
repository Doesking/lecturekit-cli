"""lecturekit/export.py 的测试（M2，第 5 层导出）。

把 tests/fixtures/ 下的样例数据拼成一个 out/ 目录结构（不编号的新路径约定：
out/generate、out/verify、out/sources.json、out/segment、out/input），
跑 export.run_export()，再按验收标准断言。

fixtures 说明：entries.json 8 条（7 条有权威来源会通过、1 条被验证门删除），
sources.json 7 条（权威时间戳与 entries.json 自带的 start 故意不同，用来验证
"溯源以 sources.json 为准，不用 entries.json 的 source"这条红线）。

真实仓库里的样例（Doesking/lecture-kit examples/output-sample/）目前 entries.json
和 sources.json 还对不上（Workbuddy 还在补稳定 id），所以这里没有直接拿那份样例当
测试固件，改用一份内部一致、字段名完全照抄真实 schema（kind/term/text/quote/start
+ kind/term/start/source_time/quote）的最小样例，保证测试确定、可读。等 Workbuddy
把 id 字段和 entries/sources 对齐之后，把 JOIN_KEY_FIELDS 改成 ("id",)，直接换上
真实样例即可，不需要改其它逻辑。

需要 genanki（项目的真实依赖，不在这次交付的沙箱里可装）才能跑完整 pipeline；
没装的环境里这个文件整体跳过。
"""
from __future__ import annotations

import json
import shutil
import sqlite3
import zipfile
from pathlib import Path

import pytest

genanki = pytest.importorskip("genanki")

from lecturekit import export  # noqa: E402  (import 放在 importorskip 之后)

FIXTURES = Path(__file__).parent / "fixtures"


def make_out_dir(tmp_path: Path, *, recording_name: str = "测试课录音") -> Path:
    out = tmp_path / "out"
    shutil.copytree(FIXTURES / "generate", out / "generate")
    shutil.copytree(FIXTURES / "verify", out / "verify")
    shutil.copytree(FIXTURES / "segment", out / "segment")
    shutil.copy(FIXTURES / "sources.json", out / "sources.json")
    input_dir = out / "input"
    input_dir.mkdir(parents=True)
    (input_dir / f"{recording_name}.wav").write_bytes(b"")
    return out


# ---------------------------------------------------------------------------
# TC1 deck 完整性
# ---------------------------------------------------------------------------

def test_deck_card_count_matches_kept(tmp_path):
    out = make_out_dir(tmp_path)
    result = export.run_export(out)

    assert result.card_count == 7  # 与 verify_report.json 的 kept 对得上
    deck_path = result.out_dir / "deck.apkg"
    assert deck_path.is_file() and deck_path.stat().st_size > 0

    with zipfile.ZipFile(deck_path) as zf:
        assert "collection.anki2" in zf.namelist()
        with zf.open("collection.anki2") as f:
            db_bytes = f.read()
    db_path = tmp_path / "collection.anki2"
    db_path.write_bytes(db_bytes)
    conn = sqlite3.connect(db_path)
    try:
        (note_count,) = conn.execute("select count(*) from notes").fetchone()
    finally:
        conn.close()
    assert note_count == result.card_count == 7


# ---------------------------------------------------------------------------
# TC2 / TC2b quiz 正确性
# ---------------------------------------------------------------------------

def test_quiz_mc_questions_well_formed(tmp_path):
    out = make_out_dir(tmp_path)
    result = export.run_export(out)
    quiz_md = (result.out_dir / "quiz.md").read_text(encoding="utf-8")

    assert "## 选择题" in quiz_md and "## 判断题" in quiz_md
    assert result.mc_count > 0

    # definition 条目有 3 条（流水线/红线约束/错误处理），同主题干扰项池够用，
    # 应该都能出题（不应该被跳过）。
    assert result.mc_count == 3
    assert result.skipped_quiz_keys == []


def test_quiz_tf_mixed_true_false_and_sourced(tmp_path):
    out = make_out_dir(tmp_path)
    result = export.run_export(out)

    items, _ = export.join_entries_and_sources(
        export.load_entries(out / "generate" / "entries.json"),
        export.load_authoritative_sources(out / "sources.json"),
    )
    tf_questions = export.build_tf_questions(items)

    assert result.tf_count == len(tf_questions) == 2  # cause 1 条 + confusion 1 条
    answers = {q["answer"] for q in tf_questions}
    assert answers == {"对", "错"}  # 不能全真或全假（Q4）

    for q in tf_questions:
        assert q["quote"]
        assert q["source_display"]
        if q["answer"] == "错":
            # 假陈述的解析必须引用原文真实内容，不是凭空编的
            assert q["quote"] in q["explanation"]


def test_quiz_distractors_do_not_duplicate_correct_answer(tmp_path):
    out = make_out_dir(tmp_path)
    result = export.run_export(out)
    items, _ = export.join_entries_and_sources(
        export.load_entries(out / "generate" / "entries.json"),
        export.load_authoritative_sources(out / "sources.json"),
    )
    mc_questions, _ = export.build_mc_questions(items)
    for q in mc_questions:
        option_texts = [line.split(". ", 1)[1] for line in q["options"]]
        assert len(option_texts) == len(set(option_texts))  # 选项互不重复
        assert len(option_texts) in (3, 4)  # A-C 或 A-D


# ---------------------------------------------------------------------------
# TC3 sources.json 覆盖
# ---------------------------------------------------------------------------

def test_sources_json_coverage_and_authority(tmp_path):
    out = make_out_dir(tmp_path)
    result = export.run_export(out)
    records = json.loads((result.out_dir / "sources.json").read_text(encoding="utf-8"))

    assert len(records) == result.card_count + result.quiz_count
    for rec in records:
        assert rec["quote"]
        assert 0 <= rec["source_timestamp"] <= 175.0  # segment manifest 总时长

    # 关键红线：权威时间戳来自 out/sources.json（6.2s），不是 entries.json 自带的
    # source 字段（entries.json 里"流水线"这条没有 source 字段，若模块读错了会是别的值）。
    pipeline_card = next(r for r in records if r["summary"] == "流水线" and r["type"] == "card")
    assert pipeline_card["source_timestamp"] == 6.2


# ---------------------------------------------------------------------------
# TC4 删除隔离
# ---------------------------------------------------------------------------

def test_dropped_entry_excluded_from_deck_and_quiz(tmp_path):
    out = make_out_dir(tmp_path)
    result = export.run_export(out)

    quiz_md = (result.out_dir / "quiz.md").read_text(encoding="utf-8")
    assert "即将被删除的条目" not in quiz_md
    assert "在转写文本里找不到原文支撑" not in quiz_md

    deck_path = result.out_dir / "deck.apkg"
    with zipfile.ZipFile(deck_path) as zf:
        with zf.open("collection.anki2") as f:
            db_bytes = f.read()
    db_path = tmp_path / "collection_check.anki2"
    db_path.write_bytes(db_bytes)
    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute("select flds from notes").fetchall()
    finally:
        conn.close()
    all_fields_text = "\n".join(r[0] for r in rows)
    assert "即将被删除的条目" not in all_fields_text
    assert "在转写文本里找不到原文支撑" not in all_fields_text


def test_dropped_leak_in_sources_is_rejected(tmp_path):
    out = make_out_dir(tmp_path)
    # 人为构造一个 bug：验证门报告删除的条目又出现在权威 sources.json 里。
    sources_path = out / "sources.json"
    sources = json.loads(sources_path.read_text(encoding="utf-8"))
    sources.append(
        {
            "id": "definition-47b4ba3e",
            "kind": "definition",
            "term": "即将被删除的条目",
            "start": 130.0,
            "source_time": "02:10",
            "quote": "这是一条在转写文本里找不到原文支撑、会被验证门删除的条目。",
        }
    )
    sources_path.write_text(json.dumps(sources, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(export.ExportError, match="又出现在权威"):
        export.run_export(out)


# ---------------------------------------------------------------------------
# TC5 / TC5b 常量稳定性
# ---------------------------------------------------------------------------

def test_model_id_constants_are_fixed(tmp_path):
    out = make_out_dir(tmp_path)
    result1 = export.run_export(out)
    shutil.rmtree(result1.out_dir)
    result2 = export.run_export(out)

    assert export.MODEL_ID_CLOZE == 1746830529
    assert export.MODEL_ID_BASIC == 1746830530
    assert result1.deck_id == result2.deck_id  # 同一节课重跑，deck_id 不变


def test_deck_id_differs_across_recordings(tmp_path):
    out_a = make_out_dir(tmp_path / "a", recording_name="中文课A")
    out_b = make_out_dir(tmp_path / "b", recording_name="中文课B")
    result_a = export.run_export(out_a)
    result_b = export.run_export(out_b)

    assert result_a.deck_name == "中文课A"
    assert result_b.deck_name == "中文课B"
    assert result_a.deck_id != result_b.deck_id


# ---------------------------------------------------------------------------
# TC6 独立可跑（export() 与 run_export() 产出一致）
# ---------------------------------------------------------------------------

def test_export_entrypoint_matches_run_export(tmp_path):
    out = make_out_dir(tmp_path)
    out_dir = export.export(out)
    assert out_dir == out / "export"
    assert (out_dir / "deck.apkg").is_file()
    assert (out_dir / "quiz.md").is_file()
    assert (out_dir / "sources.json").is_file()
    # export.py 自己不负责组装 --out 根目录的五件套（Q9：那是 run 命令的事）。
    assert not (out / "notes.md").exists()


# ---------------------------------------------------------------------------
# TC7 时间戳越界必须报错，不能静默写入
# ---------------------------------------------------------------------------

def test_timestamp_out_of_range_raises(tmp_path):
    out = make_out_dir(tmp_path)
    sources_path = out / "sources.json"
    sources = json.loads(sources_path.read_text(encoding="utf-8"))
    sources[0]["start"] = 9999.0  # 远超 175.0s 的录音总时长
    sources_path.write_text(json.dumps(sources, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(export.ExportError, match="越界"):
        export.run_export(out)


# ---------------------------------------------------------------------------
# 干扰项不足时跳过，不编造（Q6）
# ---------------------------------------------------------------------------

def test_mc_question_skipped_when_not_enough_distractors():
    only_item = export.JoinedItem(
        key=("definition", "唯一概念"),
        kind="definition",
        term="唯一概念",
        text="这门课只讲了这一个概念。",
        quote="这门课只讲了这一个概念。",
        timestamp=12.0,
        source_display="00:12",
    )
    questions, skipped = export.build_mc_questions([only_item])
    assert questions == []
    assert skipped == [only_item]
