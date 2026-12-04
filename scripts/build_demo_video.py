#!/usr/bin/env python3
"""Build the LectureKit M3 demo video per docs/demo-video.md.

Storyboard S1-S7, ~50s, 1920x1080@30fps. Real assets:
  - audio: examples/中文课5分钟.wav (S2 clip) + local TTS voice-over (other beats)
  - content: examples/output-wav/ (notes.md / quiz.md / deck.apkg / sources.json)
Only number in the whole video: "1小时课 -> 10分钟出包" (S6).
"""
import os, re, subprocess, math, json, random
from PIL import Image, ImageDraw, ImageFont

ROOT = "/Users/chrishang/Documents/lecturekit"
EX = f"{ROOT}/examples"
OUT = f"{EX}/output-wav"
FPS = 30
W, H = 1920, 1080
BG = (11, 14, 20)          # dark bg
FG = (235, 238, 245)       # near-white
ACC = (79, 140, 255)       # accent blue
DIM = (130, 140, 160)      # muted
GREEN = (63, 185, 110)
FONT_B = "/System/Library/Fonts/STHeiti Medium.ttc"
FONT_L = "/System/Library/Fonts/STHeiti Light.ttc"

def f(size, bold=True):
    return ImageFont.truetype(FONT_B if bold else FONT_L, size)

def draw_text(d, xy, text, size, color=FG, bold=True, anchor="mm", font=None, tracking=0):
    font = font or f(size, bold)
    d.text(xy, text, font=font, fill=color, anchor=anchor)

def clip(text, n):
    return text if len(text) <= n else text[:n] + "…"

# ---- real content ----
notes_md = open(f"{OUT}/notes.md", encoding="utf-8").read()
quiz_md = open(f"{OUT}/quiz.md", encoding="utf-8").read()
sources = json.load(open(f"{OUT}/sources.json", encoding="utf-8"))
def src(kind, term):
    for s in sources:
        if s.get("kind") == kind and s.get("term") == term:
            return s
    return sources[0]
CARD_SRC = src("definition", "量词")            # [来源 00:12]
S5_TERM = CARD_SRC["term"]; S5_TIME = CARD_SRC["source_time"]; S5_QUOTE = CARD_SRC["quote"]
QUIZ_LINE = "1. 下列关于「双」的描述，正确的是："

# ---- audio: VO (TTS, rights-clean) ----
VO = {
    "vo1": "上课听完就忘，整理笔记要很久，做卡片更久。",
    "vo3": "一条命令。",
    "vo4": "笔记、记忆卡、自测题，一次全出。",
    "vo5": "每一张都标着来源，错了查得到。",
    "vo6": "一小时课，十分钟出包。",
    "vo7": "本地免费，中文优先。",
}
def make_vo():
    for k, t in VO.items():
        aiff = f"/tmp/{k}.aiff"; txt = f"/tmp/{k}.txt"; wav = f"/tmp/{k}.wav"
        open(txt, "w", encoding="utf-8").write(t)
        subprocess.run(["say", "-v", "Tingting", "-r", "160", "-f", txt, "-o", aiff], check=True)
        subprocess.run(["/opt/homebrew/bin/ffmpeg", "-y", "-i", aiff, "-ar", "44100", "-ac", "1", "-c:a", "pcm_s16le", wav],
                       check=True, capture_output=True)
        os.remove(aiff); os.remove(txt)
    print("VO generated")

def dur(f):
    r = subprocess.run(["/opt/homebrew/bin/ffmpeg", "-i", f], capture_output=True, text=True)
    m = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", r.stderr)
    return int(m.group(1))*3600 + int(m.group(2))*60 + float(m.group(3))

# beats: (name, start, end)
BEATS = [("S1",0,4),("S2",4,11),("S3",11,17),("S4",17,28),("S5",28,35),("S6",35,43),("S7",43,50)]

def build_audio(outwav):
    parts = []  # (wav, delay_s)
    # S2: real lesson clip (first 7s)
    clipwav = "/tmp/s2_clip.wav"
    subprocess.run(["/opt/homebrew/bin/ffmpeg","-y","-i",f"{EX}/中文课5分钟.wav","-t","7","-ar","44100","-ac","1","-c:a","pcm_s16le",clipwav],
                   check=True, capture_output=True)
    parts.append((clipwav, 4.0))
    # VO segments at their beats
    vo_at = {"vo1":0.3,"vo3":11.3,"vo4":17.3,"vo5":28.3,"vo6":35.3,"vo7":43.3}
    for k, delay in vo_at.items():
        parts.append((f"/tmp/{k}.wav", delay))
    # build with adelay + amix
    inputs = []
    filt = []
    for i,(w,d) in enumerate(parts):
        inputs += ["-i", w]
        ms = int(d*1000)
        filt.append(f"[{i}:a]adelay={ms}:all=1[a{i}]")
    filt.append("".join(f"[a{i}]" for i in range(len(parts))) + f"amix=inputs={len(parts)}:duration=longest:normalize=0[out]")
    filt.append("[out]apad=whole_dur=48.5[out2]")
    subprocess.run(["/opt/homebrew/bin/ffmpeg","-y",*inputs,"-filter_complex",";".join(filt),
                    "-map","[out2]","-ar","44100","-ac","1","-c:a","pcm_s16le",outwav],
                   check=True, capture_output=True)
    print("audio built:", round(dur(outwav),1), "s")

# ---- frames ----
def base():
    img = Image.new("RGB",(W,H),BG)
    d = ImageDraw.Draw(img)
    return img, d

def grid(d):
    for x in range(0,W,60):
        d.line([(x,0),(x,H)],fill=(18,22,30),width=1)
    for y in range(0,H,60):
        d.line([(0,y),(W,y)],fill=(18,22,30),width=1)

def fade(t, dur, total):  # alpha 0..1
    return min(1.0, t/ (dur*0.35)) if dur else 1.0

def s1(img, d, t, dur):
    a = fade(t, dur, 0)
    grid(d)
    d.rectangle([0,0,W,H],fill=(11,14,20))
    # accent bar
    d.rounded_rectangle([W/2-260, 380, W/2+260, 386], 4, fill=ACC)
    # title
    draw_text(d,(W/2,470),"LectureKit",150,FG,bold=True)
    draw_text(d,(W/2,600),"把录音变成学习包",60,DIM,bold=False)
    draw_text(d,(W/2,700),"录音  →  笔记 · 卡片 · 测验",48,(90,100,120),bold=False)

def s2(img, d, t, dur):
    tt = t  # time in beat
    grid(d)
    d.rectangle([0,0,W,H],fill=(11,14,20))
    # player card
    cx, cy = W/2, H/2
    d.rounded_rectangle([cx-520,cy-260,cx+520,cy+260],24,fill=(18,22,30),outline=(40,46,60),width=2)
    # play triangle
    d.polygon([(cx-70,cy-160),(cx-70,cy-60),(cx+10,cy-110)],fill=ACC)
    # label
    draw_text(d,(cx+40,cy-110),"中文课堂 · 量词",52,FG,bold=True)
    # waveform (animated bars)
    n=44; bx=cx-440; bw=18; gap=4; basey=cy+10
    for i in range(n):
        ph = math.sin((tt*6)+(i*0.55))
        h = 14 + (abs(ph)*120) if i < int((tt/7.0)*n) else 8
        d.rounded_rectangle([bx+i*(bw+gap),basey-h/2,bx+i*(bw+gap)+bw,basey+h/2],4,fill=ACC if i<int((tt/7.0)*n) else (40,46,60))
    # progress line
    p = min(1.0, tt/7.0)
    d.rounded_rectangle([cx-440,cy+90,cx+440,cy+96],3,fill=(40,46,60))
    d.rounded_rectangle([cx-440,cy+90,cx-440+880*p,cy+96],3,fill=ACC)
    draw_text(d,(cx,cy+150),"正在播放…",40,DIM,bold=False)

def s3(img, d, t, dur):
    tt = t
    d.rectangle([0,0,W,H],fill=(11,14,20))
    # terminal window
    d.rounded_rectangle([W/2-640,200,W/2+640,880],18,fill=(16,19,26),outline=(45,52,68),width=2)
    # title bar
    d.rounded_rectangle([W/2-640,200,W/2+640,262],18,fill=(24,28,38))
    d.rectangle([W/2-640,240,W/2+640,262],fill=(24,28,38))
    for i,c in enumerate([(255,95,86),(255,189,46),(39,201,63)]):
        d.ellipse([W/2-580+i*44,222,W/2-562+i*44,240],fill=c)
    draw_text(d,(W/2,231),"zsh — lecturekit",34,DIM,bold=False)
    # typed command
    cmd="lecturekit 中文课5分钟.wav"
    chars=int(tt/6.0*len(cmd))
    typed=cmd[:chars]
    draw_text(d,(W/2-580,340),"~ %",38,(120,130,150),bold=False,anchor="lm")
    draw_text(d,(W/2-500,340),typed,38,FG,bold=False,anchor="lm")
    if chars<len(cmd):
        draw_text(d,(W/2-500+len(typed)*20+8,340),"▍",38,ACC,bold=False,anchor="lm")
    else:
        # running bar
        p=min(1.0,(tt-6.0)/1.0) if tt>6 else 0
        draw_text(d,(W/2-580,460),"处理中…",38,DIM,bold=False,anchor="lm")
        d.rounded_rectangle([W/2-580,500,W/2+580,508],4,fill=(40,46,60))
        d.rounded_rectangle([W/2-580,500,W/2-580+1160*p,508],4,fill=ACC)

def s4(img, d, t, dur):
    tt = t
    d.rectangle([0,0,W,H],fill=(11,14,20))
    draw_text(d,(W/2,150),"学习包（三件套）",64,FG,bold=True)
    panels=[("笔记 · notes.md",[("量词","中文里很重要的一个部分"),("本","专门用来数书和本子"),("张","用来数扁平的东西")]),
            ("卡片 · deck.apkg",[("量词 →","中文里很重要的一个部分"),("本 →","专门用来数书和本子")]),
            ("测验 · quiz.md",[("Q1","「双」用来数什么？ 答:A"),("Q2","「件」用来数什么？ 答:B")])]
    pw=540; gap=40; x0=W/2-(pw*3+gap*2)/2; y0=240
    for i,(title,rows) in enumerate(panels):
        px=x0+i*(pw+gap)
        appear=min(1.0,max(0.0,(tt-0.8*i)/0.6))
        off=int((1-appear)*40)
        a=int(255*appear)
        d.rounded_rectangle([px,y0+off,px+pw,y0+off+620],20,fill=(18,22,30),outline=(40,46,60),width=2)
        draw_text(d,(px+pw/2,y0+off+60),title,40,FG,bold=True)
        yy=y0+off+130
        for term,val in rows:
            draw_text(d,(px+30,yy),clip(term,14),36,ACC,bold=True,anchor="lm")
            draw_text(d,(px+30,yy+44),clip(val,22),30,DIM,bold=False,anchor="lm")
            yy+=120

def s5(img, d, t, dur):
    tt = t
    d.rectangle([0,0,W,H],fill=(11,14,20))
    zoom=1.0+min(1.0,tt/1.2)*0.12
    # card
    cw,ch=880,520; cx,cy=W/2,H/2-30
    d.rounded_rectangle([cx-cw/2,cy-ch/2,cx+cw/2,cy+ch/2],28,fill=(18,22,30),outline=ACC,width=3)
    draw_text(d,(cx,cy-ch/2+90),S5_TERM,84,FG,bold=True)
    draw_text(d,(cx,cy-30),clip(S5_QUOTE,34),40,DIM,bold=False)
    # source badge
    d.rounded_rectangle([cx-240,cy+110,cx+240,cy+190],14,fill=(28,34,48),outline=ACC,width=2)
    draw_text(d,(cx,cy+150),f"[来源 {S5_TIME}]",44,ACC,bold=True)
    draw_text(d,(cx,cy+250),"每条可溯源 · 错了查得到",34,DIM,bold=False)

def s6(img, d, t, dur):
    tt=t
    d.rectangle([0,0,W,H],fill=(11,14,20))
    grid(d)
    a=fade(tt,1.2,0)
    # big number — the ONLY number
    draw_text(d,(W/2,H/2-40),"1小时课 → 10分钟出包",130,FG,bold=True)
    draw_text(d,(W/2,H/2+120),"本地 · 免费 · 自动溯源",46,DIM,bold=False)

def s7(img, d, t, dur):
    d.rectangle([0,0,W,H],fill=(11,14,20))
    draw_text(d,(W/2,H/2-160),"安装",54,DIM,bold=False)
    # terminal line
    d.rounded_rectangle([W/2-620,H/2-90,W/2+620,H/2+60],14,fill=(16,19,26),outline=(45,52,68),width=2)
    draw_text(d,(W/2-590,H/2-15),"$ pip install -e .",44,FG,bold=False,anchor="lm")
    draw_text(d,(W/2,H/2+170),"github.com/Doesking/lecturekit-cli",52,ACC,bold=True)
    draw_text(d,(W/2,H/2+260),"本地免费 · 中英双语",40,DIM,bold=False)

RENDER={"S1":s1,"S2":s2,"S3":s3,"S4":s4,"S5":s5,"S6":s6,"S7":s7}

def render_frames(outdir):
    os.makedirs(outdir,exist_ok=True)
    idx=0
    for name,start,end in BEATS:
        fn=RENDER[name]
        nframes=int((end-start)*FPS)
        for i in range(nframes):
            t=i/FPS
            img,d=base()
            fn(img,d,t,end-start)
            img.save(f"{outdir}/f_{idx:05d}.png")
            idx+=1
    print("frames rendered:",idx)
    return idx

if __name__=="__main__":
    import sys
    make_vo()
    build_audio("/tmp/demo_audio.wav")
    n=render_frames("/tmp/demo_frames")
    subprocess.run(["/opt/homebrew/bin/ffmpeg","-y","-framerate",str(FPS),"-i","/tmp/demo_frames/f_%05d.png",
                    "-i","/tmp/demo_audio.wav","-c:v","libx264","-pix_fmt","yuv420p","-crf","20",
                    "-c:a","aac","-b:a","192k","-shortest",f"{EX}/demo-video.mp4"],check=True,capture_output=True)
    print("video built")
