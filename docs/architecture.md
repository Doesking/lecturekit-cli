# LectureKit 架构说明

> 本文说明 LectureKit 的架构、流水线与实现约定。接口契约见下文"接口契约"。

## 1. 一句话

**LectureKit：把一节课的录音交进来，拿走一套能直接用的学习包——结构化笔记 + Anki 记忆卡 + 自测题，每一条都能溯源到录音里的原话。**

- 本地优先、免费、开源；不要账号、不要 GPU、不要付费 API。
- 一条命令：`lecturekit 录音.mp3` → 一个文件夹（笔记 .md + Anki .apkg + 测验 .md）。
- 中英双语，中文优先演示。

## 2. 流水线（6 层，单向，每层可独立测试）

```
录音文件 ──▶ [1 采集/切分] ──▶ [2 转写] ──▶ [3 理解] ──▶ [4 生成] ──▶ [5 导出] ──▶ 学习包文件夹
                静音切段        faster-whisper   本地 LLM        笔记/卡片/测验   .md/.apkg
                采样率归一      (本地 CPU)      结构化抽取      逐条溯源
                                              ▲
                                        [6 验证门] —— 拦住一切无出处条目
```

| 层 | 名称 | 职责 | 关键技术 |
|---|---|---|---|
| 1 | 采集/切分 | FFmpeg 归一化采样率/声道；按静音切段，每段 ≤3 分钟，段间保留 5 秒重叠（防切断句子） | FFmpeg |
| 2 | 转写 | faster-whisper（本地，base/small 档，CPU 可跑）输出带词级时间戳的文本；术语表机制（用户可给术语 txt 先纠正人名/专有名词） | faster-whisper |
| 3 | 理解 | 本地小模型（Ollama，`qwen3:4b`）做结构化抽取：概念清单、定义、因果、公式、例子、易混点。输出 JSON，不直接出自然语言 | Ollama 本地模型 |
| 4 | 生成 | 从 JSON 生成结构化条目：cloze + 问答（单条只考一个知识点）、自测题（选择 + 判断，含干扰项与解析） | 纯 Python（JSON 条目） |
| 5 | 导出 | 笔记 `.md`、卡片 `.apkg`、测验 `.md`、`sources.json`（每条来源时间戳与原文） | genanki |
| 6 | 验证门 | 生成后逐条检查：卡片答案必须在转写文本中找到原文支撑，否则删除并记入报告；选择题正确项唯一且有原文依据；数字/公式逐字核对。不通过就不能出包 | 独立进程 |

## 3. 技术选型（全部免费开源）

| 部位 | 选型 | 原因 |
|---|---|---|
| 语言 | Python 3.11+ | 生态最全 |
| 转写 | faster-whisper | 本地 CPU 可跑，中英都好（tiny 模型 15 秒音频 2.8 秒实测） |
| 理解 | Ollama 本地模型（`qwen3:4b`） | 免费、离线；可选免费 Gemini 档，不强制 |
| 音频 | FFmpeg | 事实标准 |
| Anki 导出 | genanki | 生成标准 .apkg |
| Skill 形态 | SKILL.md + scripts/ | 复用 Agent Skill 热潮，Claude Code / Codex / Cursor 通吃 |
| 测试 | pytest + 示例 | 每层有固定输入输出，CI 全绿才合 |
| 许可 | MIT | 最利于传播 |

## 4. 仓库结构

```
lecturekit/
├── README.md                  # 30 秒讲清：是什么、为什么、一条命令
├── SKILL.md                   # Agent Skill 入口（让智能体也能跑这条流水线）
├── pyproject.toml
├── lecturekit/
│   ├── __init__.py  cli.py           # 一条命令入口
│   ├── segment.py   # 第 1 层
│   ├── transcribe.py# 第 2 层
│   ├── understand.py# 第 3 层
│   ├── generate.py  # 第 4 层
│   ├── export.py    # 第 5 层
│   └── verify.py    # 第 6 层（验证门）
├── scripts/                   # Skill 调用的脚本（与上面同源）
├── references/                # 3 个示例（中/英/播客各一，自有版权）
├── tests/                     # 每层单测 + 端到端测试
├── examples/                  # 演示用录音（5 分钟中文课）+ 输出样例
└── docs/                      # 架构说明、FAQ、路线图
```

## 5. 接口契约（实现约定）

- 每层输入输出都是**文件 + JSON**，层与层之间只通过 `out/<stage>/` 目录传数据。
- 任何一层都可以单独跑：`lecturekit transcribe in.mp3`、`lecturekit generate in.mp3`、`lecturekit verify out/`、`lecturekit export`。
- CLI 子命令：`run / segment / transcribe / understand / generate / verify / export`；`--out` 默认 `out`，`--glossary` 默认 `glossary.txt`；`lecturekit 录音.mp3` 等价于 `lecturekit run 录音.mp3`。
- 验证门是**独立进程**（`python -m lecturekit.verify out/`），引擎和调用方都别绕过它。

> 贡献者须知：**不改引擎接口**；接口如有变更，须先与维护者确认。

## 6. 验证门细则

生成后逐条检查并写报告：
- 卡片答案必须在转写文本中找到原文支撑，否则**删除**并记入报告（不静默丢数据）。
- 选择题正确项必须唯一且有原文依据；干扰项合理。
- 数字/公式逐字核对。
- 验证不通过的包**不能出包**；报告写明删了几条、为什么。

## 7. 工具保证（可测）

1. 一条命令跑通：`lecturekit examples/中文课5分钟.wav`，10 分钟内出包，不用人盯。
2. 转写：中文课堂录音关键术语错误率肉眼可接受（术语表纠正后，核心概念无错）。
3. 卡片：每张卡只考一个知识点，答案能在转写文本中找到原文支撑（验证门 100% 检查）。
4. 测验：选择题正确项唯一，干扰项合理，每题有解析和来源时间戳。
5. Anki 包：`.apkg` 在 Anki Desktop 一次导入成功，卡片数与报告一致。
6. 溯源：删掉的条目（无出处）全部列在验证报告里，不静默丢数据。
7. 双语：同一流程跑英文录音同样出包（术语表可换）。
8. 离线：拔网也能跑全流程（模型本地）；联网只用于第一次下载模型。
9. Skill：装上 SKILL.md 的 agent 能复现 CLI 的全流程。
10. Demo：30–60 秒视频，一段真实中文课录音 → 笔记 + 卡片 + 测验三件套同时出现。

以上为本工具的可测保证，发布前逐条验证。

## 8. 版权与隐私

- 只处理用户**自己有权利**的录音（自己的课、公开讲座、已授权播客）；README 写明这一点。
- 转写文本默认只存本地，不上传。
- 演示/示例素材只用**自有版权**录音（见 `references/README.md`）。
