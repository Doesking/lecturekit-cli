"""第 2 层测试：繁转简 / 缩写合并 / 术语别名 / 保守术语替换。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from lecturekit import transcribe  # noqa: E402


def test_t2s_converts_traditional():
    assert transcribe._t2s("同學們好，歡迎來到課堂") == "同学们好，欢迎来到课堂"


def test_merge_spelled_acronyms():
    assert transcribe._merge_spelled_acronyms("不接入任何付费。A、P、I，不购买") \
        == "不接入任何付费。API，不购买"
    assert transcribe._merge_spelled_acronyms("都在C、T、U、上完成") \
        == "都在CTU、上完成"


def test_merge_does_not_touch_normal_text():
    assert transcribe._merge_spelled_acronyms("这是正常的句子") == "这是正常的句子"


def test_correct_terms_latin_case():
    text, corrections = transcribe._correct_terms(
        "使用 Markdown 输出", [("Markdown", "Markdown")])
    assert text == "使用 Markdown 输出"
    assert corrections == []


def test_correct_terms_latin_close_spelling():
    text, corrections = transcribe._correct_terms(
        "调用 olema 模型", [("Ollama", "Ollama")])
    assert "Ollama" in text
    assert len(corrections) == 1


def test_correct_terms_alias_exact():
    # 显式别名：错形 => 标准词形（精确替换，先于模糊规则）
    text, corrections = transcribe._correct_terms(
        "使用 Silence Satellite 过滤器", [("Silence Satellite", "silencedetect")])
    assert text == "使用 silencedetect 过滤器"
    assert corrections == [{"from": "Silence Satellite", "to": "silencedetect",
                            "method": "alias"}]


def test_correct_terms_alias_mixed_cjk():
    text, corrections = transcribe._correct_terms(
        "选用 Intba亮化 的模型", [("Intba亮化", "Int8量化")])
    assert text == "选用 Int8量化 的模型"
    assert corrections[0]["method"] == "alias"


def test_correct_terms_cjk_one_char_diff():
    text, corrections = transcribe._correct_terms(
        "这是结构画抽取层", [("结构化抽取", "结构化抽取")])
    assert text == "这是结构化抽取层"
    assert corrections == [{"from": "结构画抽取", "to": "结构化抽取", "method": "cjk"}]


def test_correct_terms_cjk_no_false_positive():
    text, corrections = transcribe._correct_terms(
        "第一层负责静音切分分", [("静音切分", "静音切分")])
    assert text == "第一层负责静音切分分"
    assert corrections == []


def test_correct_terms_cjk_two_char_term_skipped():
    text, corrections = transcribe._correct_terms(
        "接口契约以设计为准", [("约束", "约束")])
    assert text == "接口契约以设计为准"
    assert corrections == []


def test_correct_terms_cjk_window_with_punctuation_skipped():
    text, corrections = transcribe._correct_terms(
        "直接验证，不需要音频", [("验证门", "验证门")])
    assert text == "直接验证，不需要音频"
    assert corrections == []


def test_load_glossary(tmp_path):
    p = tmp_path / "g.txt"
    p.write_text("# 注释\nAPI\n\nSilence Satellite => silencedetect\n", encoding="utf-8")
    assert transcribe.load_glossary(p) == [
        ("API", "API"), ("Silence Satellite", "silencedetect")]
    assert transcribe.load_glossary(None) == []
    assert transcribe.load_glossary(tmp_path / "missing.txt") == []
