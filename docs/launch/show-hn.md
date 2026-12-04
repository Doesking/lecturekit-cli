# Show HN 首发帖草稿（M4 · 只写稿，不发布）

> 状态：**草稿，待 Yuna 审过、且设计 §7 全部 10 条验收通过后再定发布时间。**
> 红线：标题讲 **audio-first 缺口**，不讲"AI 学习"这类大词；不夸大数字（准确率/耗时实测再写）。

## 提交标题（英文，HN 受众）

```
Show HN: LectureKit – Audio-first learning pack: lecture recording → notes, Anki cards, quiz, each traceable to source
```

## 正文（HN self-post）

Every learning tool I found starts from notes you already wrote. LectureKit starts from the thing you actually have: the recording. Drop in an MP3/WAV/M4A of a class, lecture, or podcast and get back a folder with:

- **notes.md** – structured notes (concepts → definitions → examples → confusables)
- **deck.apkg** – Anki deck (cloze + Q&A, one fact per card), imports in one click
- **quiz.md** – self-test (multiple choice + true/false, with distractors & explanations)
- **sources.json** – traceability index: every card/quiz item carries `[来源 MM:SS]` + the original quote
- **verify_report.json** – a verification gate report: items whose quote can't be found in the transcript are dropped, and the drop is recorded, never silently lost

The verification gate is the moat: no item ships without a source the transcript can actually support.

Chinese-first: a Mandarin lesson recording → Mandarin cards + Mandarin quiz, out of the box; English works the same.

Free, local-first, MIT: faster-whisper (CPU) + a local Ollama model (`qwen3:4b`), no account, no GPU, no paid API, no upload. Offline after the first model download.

One command:

```
pip install git+https://github.com/Doesking/lecturekit-cli.git
lecturekit recording.mp3
```

Demo video (48.5s): https://github.com/Doesking/lecturekit-cli/blob/main/examples/demo-video.mp4

Built as a small pipeline (segment → transcribe → understand → generate → verify → export), each layer independently testable, so it's reproducible and auditable.

Would love feedback, especially on: transcription accuracy for Chinese with the `small` model, and how the traceability gate should handle edge cases.

## 发布前检查

- [ ] Yuna 验收设计 §7 全部 10 条通过
- [ ] Yuna 审过本篇
- [ ] 标题无"AI 学习"大词，突出 audio-first 缺口
- [ ] 数字均实测（如 69s 出包、验证门 14/14 通过），不夸口
- [ ] 仓库公开、README 定稿、MIT 无遗漏
