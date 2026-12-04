"""层间文件契约（占位版）。

红线：接口契约以 Yuna 总设计第 4 节为准。以下为引擎侧按任务书推导的默认实现，
标注 TODO(Yuna) 的字段等总设计方案对齐后整体替换，不允许引擎私自改契约。
"""

# ---------------------------------------------------------------
# out/segment/manifest.json
# ---------------------------------------------------------------
SPLIT_MANIFEST = {
    "version": 1,  # TODO(Yuna): 契约版本号
    "source": "course.m4a",
    "max_segment_seconds": 180,
    "segments": [
        {
            "index": 0,
            "file": "segment_000.wav",
            "start": 0.0,      # 秒
            "end": 123.4,
            "duration": 123.4,
        }
    ],
}

# ---------------------------------------------------------------
# out/transcribe/segment_NNN.json
# ---------------------------------------------------------------
TRANSCRIPT_SCHEMA = {
    "version": 1,  # TODO(Yuna)
    "segment_index": 0,
    "language": "zh",
    "text": "整段转写文本",
    "words": [
        {"text": "今天", "start": 0.12, "end": 0.45},  # 词级时间戳
    ],
}

# ---------------------------------------------------------------
# out/03_extract/notes.json
# ---------------------------------------------------------------
NOTES_SCHEMA = {
    "version": 1,  # TODO(Yuna)
    "title": "课程标题",
    "summary": "一句话总结",
    "sections": [
        {
            "heading": "章节标题",
            "start": 12.0,  # 对应录音时间轴（秒）
            "points": ["要点 1", "要点 2"],
        }
    ],
}
