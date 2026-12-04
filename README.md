# LectureKit

**把一节课的录音，变成一套能直接用的学习包。**

```
输入：一段录音（.mp3 / .wav / .m4a）——课堂、讲座、播客都行
                │
                ▼
        ┌ 转写 → 理解 → 生成 → 验证 ┐
                │
                ▼
输出：out/ 文件夹，五件套
  notes.md            结构化笔记（概念、定义、例子、易混点）
  deck.apkg           Anki 记忆卡包，直接导入 Anki Desktop
  quiz.md             自测题（选择 + 判断，含干扰项与解析）
  sources.json        每条卡/题的来源时间戳与原文引用
  verify_report.json  验证报告（删了哪些条目、为什么）
```

每张卡、每道题都带 `[来源 12:34]` 时间戳和录音原文短引用。**溯源不到的条目不会出包**——验证门逐条检查，删掉的条目写进验证报告，不会静默丢数据。

本地命令行工具，中文优先，中英双语。免费开源（MIT）。一条命令：

```bash
lecturekit 录音.mp3
```

1 小时课，10 分钟内出包。

<video src="examples/demo-video.mp4" controls width="100%"></video>

---

## 我为什么做这个

课听完就忘。整理笔记，1 小时课要花 2–3 小时；做记忆卡更费时间。市面上的学习工具都是从"你已经写好的文档"出发，没一个直接吃录音的；会议工具只做纪要，不做学习包。

LectureKit 想解决的就是这个：录音进来，学习包出去，而且每条内容都有出处，错了能查回去。

## 为什么值得用

- **直接吃录音**：不用先把录音整理成文档，录音就是输入。
- **中文优先**：中文课堂录音 → 中文卡片 → 中文测验，一次到位；英文同样支持，演示第一例就是中文课。
- **每条都能溯源**：内容错了，能查回录音原话，找到出处。
- **本地免费**：默认全本地（faster-whisper 转写 + Ollama 本地小模型），零费用、零上传、不绑卡；可选接免费 Gemini，不强制。

## 安装

```bash
# 需要 Python 3.11+、FFmpeg、Ollama（本地模型，独立服务）
pip install git+https://github.com/Doesking/lecturekit-cli.git
ollama pull qwen3:4b        # 理解层模型（首次联网下载，之后离线可跑）
lecturekit --help
```

> 上架 PyPI 后，安装命令改为 `pip install lecturekit`。

## 示例

```bash
lecturekit examples/中文课5分钟.wav
```

演示用的 5 分钟中文课录音在 `examples/` 里，更多示例素材在 `references/`（自有版权录音）。我拿这段 5 分钟中文课试过：69 秒出包，14 条全过验证。

## 开发

```bash
git clone https://github.com/Doesking/lecturekit-cli.git
cd lecturekit-cli
python3.11 -m venv .venv && source .venv/bin/activate
pip install -e .
pytest
```

## 只处理你有权利的录音

只处理你自己有权利的录音（自己的课、公开讲座、已授权播客）。转写文本默认只存本地。见 [docs/architecture.md](docs/architecture.md#8-版权与隐私)。

## 协议

MIT。本地优先、免费、开源；不要账号、不要 GPU、不要付费 API。
