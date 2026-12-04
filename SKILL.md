---
name: lecturekit
description: Turn a lecture recording into notes, Anki cards and a quiz.
version: 0.1.0
author: LectureKit Team
license: MIT
platforms: [linux, macos]
metadata:
  lecturekit:
    tags: [audio, transcription, learning, anki, cli, pipeline]
    related_skills: []
---

# LectureKit Skill

> **v0.1.0（2026-12-04）**——本 Skill 与 LectureKit CLI 的最终接口一致，命令均已实测。接口契约见 [docs/architecture.md](docs/architecture.md#5-接口契约)。

把一段课堂/讲座/播客录音，变成一套能直接用的学习包：结构化笔记（`.md`）+ Anki 记忆卡（`.apkg`）+ 自测题（`.md`），每一条都带 `[来源 时间戳]` 原文引用。中文优先，中英双语。

## When to Use

- 用户给了一段录音（课堂/讲座/播客），要一套可用的学习资料（笔记 + 卡片 + 测验）。
- 用户要复现 LectureKit 的一条命令流水线，或单独跑某一层（切分 / 转写 / 理解 / 生成 / 验证 / 导出）。
- 需要把录音转成 Anki 卡包、自测题，且每条都能溯源。

**Don't use for:** 从"已写好的文档"做卡片（用文档式学习工具）；实时录音/手机 App/云端账号（v1 不做）；付费 API（不接付费、不绑卡）。

## Prerequisites

- Python 3.11+，FFmpeg。
- 装包：`pip install -e .`（依赖 faster-whisper、opencc、genanki）。
- Ollama 本地模型（独立服务）：`ollama pull qwen3:4b`，并确保 `ollama serve` 已启动（离线可跑，模型在本地）。
- 转写用 faster-whisper（默认 small，本地 CPU；首次联网下载，之后缓存离线可用）。

## How to Run

```bash
# 一条命令（整条流水线：切分 → 转写 → 理解 → 生成 → 验证门 → 导出）
lecturekit 录音.mp3            # 等价于 lecturekit run 录音.mp3
# 产物默认在 out/，可指定：lecturekit run 录音.mp3 --out mypack/

# 单层可单独跑（层间只通过 out/<stage>/ 传数据；给了 source 会自动补齐前置层）
lecturekit segment in.mp3      # 第 1 层：切分（静音切段，≤3 分钟/段，5s 重叠）
lecturekit transcribe in.mp3   # 第 2 层：转写（词级时间戳 + 繁转简 + 术语表纠正）
lecturekit understand in.mp3   # 第 3 层：理解（Ollama 结构化抽取 → JSON）
lecturekit generate in.mp3     # 第 4 层：生成（笔记/卡片/测验条目 → entries.json）
lecturekit verify out/         # 第 6 层：验证门（独立进程，退出码把关）
lecturekit export --out out    # 第 5 层：导出（deck.apkg + quiz.md + sources.json）

# 术语表可选：--glossary glossary.txt（一行一词，先纠正人名/专有名词）
```

> 验证门是独立进程（`python -m lecturekit.verify out/`），`run` 会调用它并看退出码；不通过就不能出包。**不要绕过它直接 import。**

## Procedure

1. **输入**：确认录音文件存在（`.mp3`/`.wav`/`.m4a`），且用户有使用权（自己的课/公开讲座/已授权播客）。
2. **第 1 层 采集/切分**：FFmpeg 归一化采样率/声道；按静音切段，每段 ≤3 分钟，段间 5 秒重叠（防切断句子）。输出 → `out/segment/`。
3. **第 2 层 转写**：faster-whisper（small，本地 CPU）转写，带词级时间戳；繁转简 + 术语表（`glossary.txt`，可给）纠正。输出 → `out/transcribe/`。
4. **第 3 层 理解**：Ollama 本地模型（`qwen3:4b`）做结构化抽取（概念、定义、因果、公式、例子、易混点），输出 **JSON**（不直接出自然语言）→ `out/understand/`。
5. **第 4 层 生成**：从 JSON 生成结构化条目（cloze + 问答，单条只考一个知识点；自测题选择 + 判断，含干扰项与解析）→ `out/generate/entries.json`。
6. **第 6 层 验证门**（**独立进程**）：逐条按稳定 id 核对 quote 在转写文本有原文支撑，否则删除并记入报告；修正词级时间戳。**不通过就不能出包**；删掉的条目写进报告，不静默丢数据。产出 `out/notes.md`（正式笔记）、`out/sources.json`（每条的来源）、`out/verify/verify_report.json`。
7. **第 5 层 导出**：genanki 组装 `.apkg` + `quiz.md` + 导出层溯源总表 → `out/export/`。
8. **组装**：五件套归位到 `--out` 根目录——`notes.md` + `deck.apkg` + `quiz.md` + `sources.json` + `verify_report.json`。

## Verification

- 每条卡/题带 `[来源 MM:SS]` 时间戳 + 原文短引用。
- `verify_report.json` 列出删除条目（无出处），`kept + dropped == entries 总数`。
- `.apkg` 能在 Anki Desktop 一次导入成功，卡片数与 `verify_report.json` 一致。
- 中文示例跑通：`lecturekit examples/中文课5分钟.wav`（示例素材见 `references/`，自有版权；实测 69s 出五件套）。

## Pitfalls

- **溯源必须过关**：卡片答案必须在转写文本中找到原文支撑，否则删除。不要用模型"感觉对"就放行。
- **每层只走文件**：层间只通过 `out/<stage>/` 传数据，层间不要私下传变量。
- **不绕过验证门**：验证门是独立进程，引擎和调用方都别 import 直调。
- **不夸大数字**：准确率/耗时实测再写，不写"比 XX 快 N 倍"。
- **只处理自有权利录音**：README/文档写明；转写文本默认只存本地。
- **v1 只做这些**：不做实时录音、手机 App、账号同步、付费云。

## 版本

- v0.1.0（2026-12-04）：CLI 子命令 `run/segment/transcribe/understand/generate/verify/export`；输出五件套（`notes.md` + `deck.apkg` + `quiz.md` + `sources.json` + `verify_report.json`）；理解层模型 `qwen3:4b`；验证门为独立进程。
