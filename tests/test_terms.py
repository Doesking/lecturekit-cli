"""术语归一测试：模型输出按 canonical 统一大小写。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from lecturekit import understand  # noqa: E402

TERMS = [
    ("int8亮化", "Int8量化"),
    ("int8量化", "Int8量化"),  # 小写标准形 → canonical
    ("Silence Satellite", "silencedetect"),
]


def test_norm_str_alias_and_case():
    assert understand._norm_str("选用 int8亮化的模型", TERMS) == "选用 Int8量化的模型"
    assert understand._norm_str("int8量化是技术", TERMS) == "Int8量化是技术"


def test_norm_str_does_not_touch_other_text():
    assert understand._norm_str("这是正常句子", TERMS) == "这是正常句子"


def test_normalize_terms_recursive():
    data = {"definitions": [
        {"term": "int8量化", "quote": "int8量化在CPU上", "start": 1.0},
    ]}
    out = understand._normalize_terms(data, TERMS)
    assert out["definitions"][0]["term"] == "Int8量化"
    assert out["definitions"][0]["quote"] == "Int8量化在CPU上"
    # 原输入不被修改（纯函数）
    assert data["definitions"][0]["term"] == "int8量化"


def test_normalize_terms_noop_without_terms():
    data = {"text": "int8量化"}
    assert understand._normalize_terms(data, None) == data
