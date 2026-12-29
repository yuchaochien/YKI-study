#!/usr/bin/env python3
"""Build a single, Finnish-only recording from Suomi V1.2."""
import argparse, hashlib, json, re, subprocess, tempfile, wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
def read_constant(source, name):
    m = re.search(r"const\s+" + name + r"\s*=\s*", source)
    return json.JSONDecoder().raw_decode(source[m.end():])[0]

def clean(text):
    return re.sub(r"^#{1,6}\s*", "", str(text or "").replace("**", ""), flags=re.M).strip()

def spoken(text):
    text = clean(text)
    text = re.sub(r"\s*\+\s*(?:partitive|verb|-mista)\b", "", text, flags=re.I)
    text = re.sub(r"\s+/\s+", " tai ", text)
    return text

def make_plan(source):
    units = read_constant(source, "units")
    personal = read_constant(source, "personalData")
    plan, chapters = [], []
    def add(t, pause=.45, key=True):
        t = clean(t)
        if t:
            plan.append({"key":t if key else None,"text":spoken(t),"pause":pause})
    def chapter(label, title):
        chapters.append({"label":label,"index":len(plan)})
        add(title, .85, False)
    chapter("Unit 00", "Oppitunti nolla. Minä ja arkielämäni.")
    add(personal[0], .8)
    for q in personal[2]:
        add(q[0], .65)
        add(q[2], .85)
    voc = [u for u in units if "cards" in u]
    read = [u for u in units if "articles" in u]
    for i,u in enumerate(voc,1):
        title = u["name"].split(" · ")[-1] if " · " in u["name"] else ""
        chapter(f"Unit {i:02}",f"Oppitunti {i}. {title}")
        add(u["story"],.85)
        for p in u["cards"]:
            add(p[0],.35)
            add(p[2],.5)
            if len(p)>4 and p[4]:
                for extra in p[4].splitlines():
                    extra = re.sub(r"^\s*Extra:\s*", "", extra, flags=re.I)
                    extra = extra.split("=",1)[0].strip()
                    add(extra,.55)
    for i,u in enumerate(read,1):
        chapter(f"Article set {i}",f"Lukutekstit. Osa {i}.")
        for j,a in enumerate(u["articles"]):
            add(f"Teksti {j+1}.",.35,False)
            add(a,.9)
            for p in (u.get("patterns") or [ [] for _ in u["articles"] ])[j]:
                add(p[0],.55)
    assert len(voc)==30 and len(read)==6, (len(voc),len(read))
    return plan,chapters

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--model", type=Path)
    p.add_argument("--plan-only", action="store_true")
    a=p.parse_args()
    source=(ROOT/"suomi_yki.html").read_text(encoding="utf-8")
    plan,chapters=make_plan(source)
    print(f"{len(plan)} spoken segments; {sum(len(s['text'].split()) for s in plan)} words; {len(chapters)} chapters",flush=True)
    if a.plan_only:
        return
    try:
        from piper_tts import PiperVoice
    except ImportError:
        from piper import PiperVoice
    voice=PiperVoice.load(str(a.model))
    rate=voice.config.sample_rate
    out=ROOT/"audio"
    out.mkdir(exist_ok=True)
    cues={}
    chapter_times=[]
    chapter_by_index={c["index"]:c["label"] for c in chapters}
    samples=0
    with tempfile.TemporaryDirectory() as temp:
        wav=Path(temp)/"course.wav"
        with wave.open(str(wav),"wb") as fp:
            fp.setnchannels(1)
            fp.setsampwidth(2)
            fp.setframerate(rate)
            for i,s in enumerate(plan):
                if i in chapter_by_index:
                    chapter_times.append({"label":chapter_by_index[i],"start":round(samples/rate,3)})
                start=samples/rate
                for chunk in voice.synthesize(s["text"]):
                    data=chunk.audio_int16_bytes
                    fp.writeframesraw(data)
                    samples+=len(data)//2
                end=samples/rate
                if s["key"] and end>start:
                    cues.setdefault(s["key"],[round(start,3),round(end,3)])
                silence=int(rate*s["pause"])
                fp.writeframesraw(b"\x00\x00"*silence)
                samples+=silence
                if (i+1)%100==0:
                    print(f"{i+1}/{len(plan)} segments; {samples/rate/60:.1f} audio minutes",flush=True)
        dest=out/"listen-all.mp3"
        subprocess.run(["ffmpeg","-hide_banner","-loglevel","error","-y","-i",str(wav),"-c:a","libmp3lame","-b:a","64k","-ar","22050","-ac","1","-metadata","title=Suomi – Kuuntele kaikki","-metadata","artist=Suomi Finnish Study",str(dest)],check=True)
    duration=float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",str(dest)]))
    assert abs(duration-samples/rate)<1 and len(cues)>1200 and dest.stat().st_size<95_000_000
    subprocess.run(["ffmpeg","-v","error","-i",str(dest),"-f","null","-"],check=True)
    manifest={"voice":"fi_FI-harri-medium (Piper neural Finnish)","duration":round(duration,3),"contentHash":hashlib.sha256(json.dumps(plan,ensure_ascii=False).encode()).hexdigest(),"chapters":chapter_times,"cues":cues}
    (out/"listen-all.json").write_text(json.dumps(manifest,ensure_ascii=False,separators=(",",":")),encoding="utf-8")
    print(f"Verified {duration/60:.1f} minutes, {dest.stat().st_size / 1e6:.1f} MB, {len(cues)} cues",flush=True)

if __name__=="__main__":
    main()
