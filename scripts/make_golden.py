#!/usr/bin/env python3
"""Synthesize LectureKit golden example audio from scripts via macOS `say`."""
import re, subprocess, os, sys

BASE = "/Users/chrishang/Documents/lecturekit/references"
FFMPEG = "/opt/homebrew/bin/ffmpeg"

def body(path):
    """Extract spoken body: skip leading title/blank/frontmatter (`>`/`#`) lines."""
    lines = open(path, encoding="utf-8").read().splitlines()
    i = 0
    while i < len(lines) and (lines[i].strip() == "" or lines[i].lstrip().startswith(("#", ">"))):
        i += 1
    text = "\n".join(lines[i:]).strip()
    text = re.sub(r"^#{1,6}\s+", "", text, flags=re.M)      # headers
    text = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)          # bold
    text = re.sub(r"[「」]", "", text)                        # corner quotes -> nothing (say reads fine without)
    return text

def say(text, voice, out_wav, rate=None):
    aiff = out_wav.rsplit(".", 1)[0] + ".aiff"
    tmp_txt = out_wav.rsplit(".", 1)[0] + ".txt"
    open(tmp_txt, "w", encoding="utf-8").write(text)
    cmd = ["say", "-v", voice, "-f", tmp_txt, "-o", aiff]
    if rate:
        cmd[3:3] = ["-r", str(rate)]
    subprocess.run(cmd, check=True)
    subprocess.run([FFMPEG, "-y", "-i", aiff, "-ar", "44100", "-ac", "1", "-c:a", "pcm_s16le", out_wav],
                   check=True, capture_output=True)
    os.remove(aiff); os.remove(tmp_txt)
    return out_wav

def dur(wav):
    r = subprocess.run([FFMPEG, "-i", wav], capture_output=True, text=True)
    m = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", r.stderr)
    if not m: return 0
    h, mi, s = int(m.group(1)), int(m.group(2)), float(m.group(3))
    return h*3600 + mi*60 + s

def concat(parts, out_wav):
    """Concatenate wavs with 0.5s silence between, same format."""
    lst = out_wav.rsplit(".", 1)[0] + ".list"
    with open(lst, "w") as f:
        for p in parts:
            f.write(f"file '{p}'\n")
    sil = out_wav.rsplit(".", 1)[0] + ".sil.wav"
    subprocess.run([FFMPEG, "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono",
                    "-t", "0.5", "-ar", "44100", "-ac", "1", "-c:a", "pcm_s16le", sil], check=True, capture_output=True)
    with open(lst, "a") as f:
        f.write(f"file '{sil}'\n")
    subprocess.run([FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", out_wav],
                   check=True, capture_output=True)
    for f in [lst, sil]:
        try: os.remove(f)
        except: pass
    return out_wav

# 1. Chinese lesson
zh = body(f"{BASE}/zh-lesson/script.md")
say(zh, "Tingting", f"{BASE}/zh-lesson/audio/zh-lesson.wav", rate=150)
print("zh-lesson duration:", round(dur(f"{BASE}/zh-lesson/audio/zh-lesson.wav"),1), "s")

# 2. English lesson
en = body(f"{BASE}/en-lesson/script.md")
say(en, "Samantha", f"{BASE}/en-lesson/audio/en-lesson.wav", rate=140)
print("en-lesson duration:", round(dur(f"{BASE}/en-lesson/audio/en-lesson.wav"),1), "s")

# 3. Podcast (two voices, alternating segments)
pod = body(f"{BASE}/podcast/script.md")
segments = []  # list of (tag, text)
for line in pod.splitlines():
    m = re.match(r"^\[(HOST|GUEST)\]\s*(.*)$", line.strip())
    if m:
        segments.append((m.group(1), m.group(2)))
print("podcast segments:", len(segments))
host_voice, guest_voice = "Samantha", "Daniel"
tmp_parts = []
for idx, (who, text) in enumerate(segments):
    if not text:
        continue
    voice = host_voice if who == "HOST" else guest_voice
    p = f"/tmp/pod_part_{idx}_{who}.wav"
    say(text, voice, p, rate=150)
    tmp_parts.append(p)
    print(f"  part {idx} [{who}] dur={round(dur(p),1)}s")
concat(tmp_parts, f"{BASE}/podcast/audio/podcast.wav")
print("podcast duration:", round(dur(f"{BASE}/podcast/audio/podcast.wav"),1), "s")
print("DONE")
