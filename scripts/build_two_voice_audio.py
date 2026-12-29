#!/usr/bin/env python3
"""Render and assemble the approved two-voice Finnish course."""
import argparse, hashlib, json, re, subprocess, tempfile, time, wave
from pathlib import Path
from collections import Counter
from build_audio import ROOT, make_plan, read_constant, clean

MALE, FEMALE = "M1", "F3"
PARTS = 12

def mixed_plan(source):
    plan, chapters = make_plan(source)
    personal=read_constant(source,"personalData")
    units=read_constant(source,"units")
    # Assign roles by the actual course structure, asserting every cue aligns.
    pos=0
    def take(voice,key=None,check=False):
        nonlocal pos
        seg=plan[pos]
        if check:
            assert seg["key"]==clean(key), (pos,seg["key"],key)
        seg["voice"]=voice
        pos+=1
    take(MALE)
    take(MALE,personal[0],True)
    for q in personal[2]:
        take(FEMALE,q[0],True)
        take(MALE,q[2],True)
    voc=[u for u in units if "cards" in u]
    read=[u for u in units if "articles" in u]
    for i,u in enumerate(voc,1):
        take(MALE)
        take(FEMALE if i%2 else MALE,u["story"],True)
        for p in u["cards"]:
            take(MALE,p[0],True)
            take(FEMALE if i%2==0 else MALE,p[2],True)
            if len(p)>4 and p[4]:
                for extra in p[4].splitlines():
                    extra=re.sub(r"^\s*Extra:\s*","",extra,flags=re.I)
                    extra=extra.split("=",1)[0].strip()
                    if clean(extra):
                        take(MALE,extra,True)
    ix=0
    for u in read:
        take(MALE)
        for j,a in enumerate(u["articles"]):
            voice=FEMALE if ix%2==0 else MALE
            take(voice)
            take(voice,a,True)
            for p in (u.get("patterns") or [[] for _ in u["articles"]])[j]:
                if clean(p[0]):
                    take(MALE,p[0],True)
            ix+=1
    assert pos==len(plan),(pos,len(plan))
    assert len(personal[2])==10 and ix==18
    return plan,chapters

def plan_hash(plan):
    return hashlib.sha256(json.dumps(plan,ensure_ascii=False).encode()).hexdigest()

def boundaries(plan,parts):
    # Split at complete utterance boundaries, balancing character count plus call overhead.
    weights=[len(s["text"])+50 for s in plan]
    total=sum(weights)
    edges=[0]
    count=0
    for i,w in enumerate(weights):
        count+=w
        if len(edges)<parts and count>=total*len(edges)/parts:
            edges.append(i+1)
    edges.append(len(plan))
    assert len(edges)==parts+1 and all(a<b for a,b in zip(edges,edges[1:]))
    return list(zip(edges,edges[1:]))

def pronounce(text):
    text=re.sub(r"[ \t]+"," ",text).strip()
    if text and text[-1] not in ".!?…":
        text+="."
    return text

def render(plan,chapters,edges,part,out):
    import numpy as np
    from supertonic import TTS
    tts=TTS(auto_download=True)
    styles={v:tts.get_voice_style(voice_name=v) for v in (MALE,FEMALE)}
    rate=int(tts.sample_rate)
    start_i,end_i=edges[part]
    cues={}
    chapter_times=[]
    chapter_by_index={c["index"]:c["label"] for c in chapters}
    samples=0
    started=time.monotonic()
    out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        wavpath=Path(temp)/"part.wav"
        with wave.open(str(wavpath),"wb") as f:
            f.setnchannels(1); f.setsampwidth(2); f.setframerate(rate)
            for i in range(start_i,end_i):
                seg=plan[i]
                if i in chapter_by_index:
                    chapter_times.append({"label":chapter_by_index[i],"start":samples/rate})
                start=samples/rate
                text=pronounce(seg["text"])
                wav,duration=tts.synthesize(text=text,voice_style=styles[seg["voice"]],lang="fi",total_steps=12,speed=1.0,max_chunk_length=250,silence_duration=.22)
                x=np.asarray(wav,dtype=np.float32).reshape(-1)
                actual=float(np.asarray(duration).reshape(-1)[0])
                x=x[:min(len(x),max(1,int(actual*rate)))]
                assert len(x)>rate*.08 and np.all(np.isfinite(x)) and np.max(np.abs(x))>.001, (i,text)
                # Avoid clicks on joins without affecting the spoken timing.
                fade=min(int(rate*.004),len(x)//2)
                if fade:
                    ramp=np.linspace(0,1,fade,dtype=np.float32)
                    x=x.copy(); x[:fade]*=ramp; x[-fade:]*=ramp[::-1]
                f.writeframesraw((np.clip(x,-1,1)*32767).astype("<i2").tobytes())
                samples+=len(x)
                end=samples/rate
                if seg["key"]:
                    cues.setdefault(seg["key"],[start,end])
                pause=int(rate*seg["pause"])
                f.writeframesraw(b"\0\0"*pause)
                samples+=pause
                if (i-start_i+1)%25==0:
                    print(f"Part {part:02}: {i-start_i+1}/{end_i-start_i} segments; {samples/rate/60:.1f} audio min, elapsed {(time.monotonic()-started)/60:.1f} min",flush=True)
        dest=out/f"part-{part:02}.flac"
        subprocess.run(["ffmpeg","-v","error","-y","-i",str(wavpath),"-c:a","flac","-compression_level","5",str(dest)],check=True)
    (out/f"part-{part:02}.json").write_text(json.dumps({"hash":plan_hash(plan),"part":part,"first":start_i,"end":end_i,"rate":rate,"samples":samples,"chapters":chapter_times,"cues":cues},ensure_ascii=False),encoding="utf-8")
    print(f"Verified part {part:02}: {samples/rate/60:.2f} minutes; {dest.stat().st_size/1e6:.2f} MB",flush=True)

def assemble(plan,chapters,edges,input_dir,out):
    cues={}
    timings=[]
    source_files=[]
    total_samples=0
    rate=None
    for part,(first,end) in enumerate(edges):
        data=json.loads((input_dir/f"part-{part:02}.json").read_text(encoding="utf-8"))
        assert data["hash"]==plan_hash(plan) and data["first"]==first and data["end"]==end and data["part"]==part
        if rate is None: rate=data["rate"]
        assert rate==data["rate"] and data["samples"]>0
        offset=total_samples/rate
        for key,(a,b) in data["cues"].items():
            cues.setdefault(key,[round(a+offset,3),round(b+offset,3)])
        for c in data["chapters"]:
            timings.append({"label":c["label"],"start":round(c["start"]+offset,3)})
        source_files.append((input_dir/f"part-{part:02}.flac").resolve())
        total_samples+=data["samples"]
    assert len(timings)==len(chapters)==37
    assert len(cues)==len({s["key"] for s in plan if s["key"]}) and len(cues)>1200
    duration_expected=total_samples/rate
    bitrate=next(k for k in (128,112,96,80,64,56,48) if duration_expected*k*125<93_000_000)
    out.mkdir(parents=True,exist_ok=True)
    dest=out/"listen-all.mp3"
    with tempfile.TemporaryDirectory() as temp:
        listing=Path(temp)/"concat.txt"
        listing.write_text("".join(f"file '{p}'\n" for p in source_files),encoding="utf-8")
        subprocess.run(["ffmpeg","-v","error","-y","-f","concat","-safe","0","-i",str(listing),"-af","highpass=f=55,loudnorm=I=-18:TP=-1.5:LRA=7","-c:a","libmp3lame","-b:a",f"{bitrate}k","-ar","44100" if bitrate>=96 else "32000","-ac","1","-metadata","title=Suomi – Kuuntele kaikki (two voices)","-metadata","artist=Suomi Finnish Study",str(dest)],check=True)
    duration=float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",str(dest)]))
    assert abs(duration-duration_expected)<1 and dest.stat().st_size<95_000_000
    subprocess.run(["ffmpeg","-v","error","-i",str(dest),"-f","null","-"],check=True)
    manifest={"voice":"Supertonic 3 Finnish: male M1 + female F3","duration":round(duration,3),"bitrateKbps":bitrate,"contentHash":plan_hash(plan),"chapters":timings,"cues":cues,"voiceSegments":dict(Counter(s["voice"] for s in plan))}
    (out/"listen-all.json").write_text(json.dumps(manifest,ensure_ascii=False,separators=(",",":")),encoding="utf-8")
    print(f"Verified {duration/60:.2f} minutes, {dest.stat().st_size/1e6:.2f} MB, {len(cues)} cues, {bitrate} kbps, {manifest['voiceSegments']}",flush=True)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--part",type=int)
    p.add_argument("--parts",type=int,default=PARTS)
    p.add_argument("--input",type=Path)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--plan-only",action="store_true")
    args=p.parse_args()
    source=(ROOT/"suomi_yki.html").read_text(encoding="utf-8")
    plan,chapters=mixed_plan(source)
    edges=boundaries(plan,args.parts)
    print(f"Plan: {len(plan)} segments, {len(chapters)} chapters, {dict(Counter(s['voice'] for s in plan))}; shard boundaries {edges}",flush=True)
    if args.plan_only:
        return
    if args.part is not None:
        render(plan,chapters,edges,args.part,args.out)
    elif args.input:
        assemble(plan,chapters,edges,args.input,args.out)
    else:
        raise SystemExit("Pass --part or --input")

if __name__=="__main__":
    main()
