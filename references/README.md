# LectureKit 黄金示例（Golden Examples）

> M0–M1 阶段素材。用于验证 LectureKit 流水线：录音 → 转写 → 结构化笔记/测验等。
> **每段音频均为本机合成，我们完全拥有版权，无任何第三方权利，可自由用于演示/测试。**
> 生成方式：macOS `say`（系统 TTS）+ `ffmpeg` 转码，脚本见 `../scripts/make_golden.py`。

## 文件清单

| 示例 | 音频 | 时长 | 语音 | 内容 | 已知真值（ground truth） |
|------|------|------|------|------|--------------------------|
| 中文课 | `zh-lesson/audio/zh-lesson.wav` | 4:57 | Tingting (zh_CN) | 量词教学：个/本/张/支/件/双 + 点餐对话 + 练习 | `zh-lesson/script.md` 正文 |
| 英文课 | `en-lesson/audio/en-lesson.wav` | 3:57 | Samantha (en_US) | 8 组短语动词 + 咖啡馆对话 + 填空练习 | `en-lesson/script.md` 正文 |
| 播客 | `podcast/audio/podcast.wav` | 1:48 | Samantha(主持) + Daniel(嘉宾, en_GB) | 双人对话：如何建立学习习惯 | `podcast/script.md` 正文（含 [HOST]/[GUEST] 分段） |

## 音频规格

- 格式：WAV (PCM 16-bit)，44.1 kHz，单声道
- 有效语音（已用 ffmpeg volumedetect 验证非静音）：均值 -16 ~ -19 dB，峰值 -1.6 ~ -2.4 dB

## 权利与来源（红线合规）

- 三段音频全部由本机 `say` TTS 合成，非第三方录音、非网络下载，**无版权风险**。
- 中文语音：Tingting（zh_CN，真实语音，非占位假音）；英文语音：Samantha（en_US）、Daniel（en_GB）。
- 内容为原创教学/播客脚本（见各 `script.md`），不抄袭任何已有课程或播客。
- 重新生成：`python3 ../scripts/make_golden.py`（需 macOS + ffmpeg）。

## 用途说明

- `script.md` 正文即**已知真值转写**：流水线转写结果应与正文一致（允许标点/同音字容差）。
- 播客示例额外用于**说话人分离**（diarization）验证：应能分出 HOST 与 GUEST 两条声道/两个说话人。
- 中文课、英文课示例用于验证**多语言转写**与**结构化笔记**（知识点、例句、练习抽取）。
