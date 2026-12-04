"""第 1 层单元测试：静音解析 + 切段 + 重叠逻辑（不依赖真实音频）。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from lecturekit import segment  # noqa: E402


def test_speech_segments_basic():
    segs = segment._speech_segments(6.0, [(2.0, 3.0)])
    assert segs == [(0.0, 2.0), (3.0, 6.0)]


def test_speech_segments_no_silence():
    assert segment._speech_segments(5.0, []) == [(0.0, 5.0)]


def test_cut_points_short_segment():
    # 段短于 spacing，直接 [a, b]
    cuts = segment._cut_points([(0.0, 60.0)])
    assert cuts == [0.0, 60.0]


def test_cut_points_long_segment():
    # 600s 无静音 → spacing=175 等距切点
    cuts = segment._cut_points([(0.0, 600.0)])
    assert cuts[0] == 0.0
    assert cuts[-1] == 600.0
    gaps = [b - a for a, b in zip(cuts, cuts[1:])]
    assert all(g <= segment.MAX_SEGMENT_SECONDS - segment.OVERLAP_SECONDS + 0.01
               for g in gaps)


def test_segments_with_overlap():
    # 非首段起点回退 5s（重叠），首段不回退
    segs = segment._segments_with_overlap([0.0, 100.0, 200.0])
    assert segs[0] == (0.0, 100.0)
    assert segs[1] == (95.0, 200.0)  # 100 - 5 = 95，重叠 5s


def test_overlap_respects_max():
    # 加重叠后单段仍 ≤ 180s
    cuts = segment._cut_points([(0.0, 600.0)])
    segs = segment._segments_with_overlap(cuts)
    for a, b in segs:
        assert b - a <= segment.MAX_SEGMENT_SECONDS + 0.01
