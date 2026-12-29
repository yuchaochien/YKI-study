#!/usr/bin/env python3
"""Render the complete course using a user-selected Supertonic 3 voice."""
import argparse, hashlib, json, re, subprocess, tempfile, time, wave
from pathlib import Path
import numpy as np
from supertonic import TTS
from build_audio import ROOT, make_plan

def pronounce(text):
    # Full stops help the multilingual model articulate isolated expressions.
    text = re.sub(r"\s+", " ", text).strip()
    if text and text[-1] not in ".!?…":
        text += "."
    return text

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--voice",required=True,choices=["M1","F3"])
    p.add_argument("--out",default="audio/improved")
    args=p.parse_args()
    source=(ROOT/"suomi_yki.html").read_text(encoding="utf-8")
    plan,chapters=make_plan(source)
    out=ROOT/args.out
    out.mkdir(parents=True,exist_ok=True)
    tts=TTS(auto_download=True)
    style=tts.get_voice_style(voice_name=args.voice)
    rate=int(tts.sample_rate)
    cues={}
    chapter_times=[]
    chapter_by_index={c["index"]:c["label"] for c in chapters}
    samples=0
    started=time.monotonic()
    with tempfile.TemporaryDirectory() as temp:
        wavpath=Path(temp)/"course.wav"
        with wave.open(str(wavpath),"wb") as f:
            f.setnchannels(1); f.setsampwidth(2); f.setframerate(rate)
            for i,seg in enumerate(plan):
                if i in chapter_by_index:
                    chapter_times.append({"label":chapter_by_index[i],"start":round(samples/rate,3)})
                start=samples/rate
                text=pronounce(seg["text"])
                wav,duration=tts.synthesize(text=text,voice_style=style,lang="fi",total_steps=12,speed=1.0,max_chunk_length=250,silence_duration=.22)
                x=np.asarray(wav,dtype=np.float32).reshape(-1)
                actual=float(np.asarray(duration).reshape(-1)[0])
                x=x[:min(len(x),max(1,int(actual*rate)))]
                assert len(x)>rate*.08 and np.all(np.isfinite(x)) and np.max(np.abs(x))>.001, (i,text)
                f.writeframesraw((np.clip(x,-1,1)*32767).astype("<i2").tobytes())
                samples+=len(x)
                end=samples/rate
                if seg["key"]:
                    cues.setdefault(seg["key"],[round(start,3),round(end,3)])
                pa=int(rate*seg["pause"])
                f.writeframesraw(b"\0\0"*pa)
                samples+=pa
                if (i+1)%100==0:
                    print(f"{i+1}/{len(plan)}; {samples/rate/60:.1f} audio min, elapsed {(time.monotonic()-started)/60:.1f} min",flush=True)
        dest=out/"listen-all.mp3"
        # Highest available CBR within Github's 100 MB single-file cap.
        bitrate=next(k for k in [128,112,96,80,64,56,48] if samples/rate*k*125<93_000_000)
        subprocess.run(["ffmpeg","-v","error","-y","-i",str(wavpath),"-af","highpass=f=55,loudnorm=I=-18:TP=-1.5:LRA=7","-c:a","libmp3lame","-b:a",f"{bitrate}k","-ar","44100" if bitrate>=96 else "32000","-ac","1","-metadata","title=Suomi – Kuuntele kaikki","-metadata","artist=Suomi Finnish Study",str(dest)],check=True)
    duration=float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",str(dest)]))
    assert abs(duration-samples/rate)<1 and len(cues)>1200 and dest.stat().st_size<95_000_000
    subprocess.run(["ffmpeg","-v","error","-i",str(dest),"-f","null","-"],check=True)
    manifest={"voice":f"Supertonic 3 (fi, {args.voice})","duration":round(duration,3),"bitrateKbps":bitrate,"contentHash":hashlib.sha256(json.dumps(plan,ensure_ascii=False).encode()).hexdigest(),"chapters":chapter_times,"cues":cues}
    (out/"listen-all.json").write_text(json.dumps(manifest,ensure_ascii=False,separators=(",",":")),encoding="utf-8")
    print(f"Verified {duration/60:.1f} minutes, {dest.stat().st_size / 1e6:.1f} MB, {len(cues)} cues, {bitrate} kbps",flush=True)

if __name__=="__main__":
    main()
