#!/usr/bin/env python3
"""Build a bilingual memory course, reusing the exact approved lossless Finnish voices."""
import argparse, hashlib, json, re, subprocess, tempfile, wave
from collections import Counter
from pathlib import Path
from build_audio import ROOT, read_constant, clean
from build_two_voice_audio import mixed_plan, boundaries, plan_hash, pronounce, MALE, FEMALE

SOURCE_HASH="4ee6a14d7c294a3feae187d6f556e6633fa9732bde247788166a555a1907c96f"
PARTS=12
MISSING={
    "vankilat":"prisons",
    "Kotitehtävien määrää voidaan rajoittaa opiskelijoiden hyvinvoinnin suojelemiseksi.":"The amount of homework can be limited to protect students' well-being.",
    "Vanhempien pitäisi turvata lapsensa.":"Parents should protect their children.",
    "Monet ihmiset ovat huolissaan siitä, että tekoäly voi korvata paljon työpaikkoja.":"Many people are worried that artificial intelligence could replace many jobs.",
    "Havaitsin vasta kotona, että rahani puuttuivat.":"I only noticed at home that my money was missing.",
    "Tulevaisuutta on vaikea ennustaa teknologian nopean kehityksen takia.":"The future is difficult to predict because of rapid technological development.",
}
def en_text(text):
    t=clean(text)
    t=re.sub(r"\s*/\s*", " or ",t)
    t=re.sub(r"\s*\+\s*",", ", t)
    return t.strip()

def bilingual_plan(source):
    plan, chapters=mixed_plan(source)
    assert plan_hash(plan)==SOURCE_HASH, "Finnish source no longer matches approved audio"
    units=[u for u in read_constant(source,"units") if "cards" in u]
    # Existing plan indices are never changed; English pairs are attached to core / extra records.
    pos=chapters[1]["index"]
    core=extra=0
    for u in units:
        pos+=2  # unit heading and mini story
        for p in u["cards"]:
            assert plan[pos]["key"]==clean(p[0]), (pos, p[0])
            plan[pos]["en"]=en_text(p[1]);plan[pos]["kind"]="core";core+=1
            assert plan[pos]["en"]
            pos+=1
            assert plan[pos]["key"]==clean(p[2])
            pos+=1
            for line in p[4].splitlines():
                line=re.sub(r"^\s*Extra:\s*","",line,flags=re.I)
                fi,sep,en=line.partition("=")
                fi=clean(fi)
                if not fi: continue
                assert plan[pos]["key"]==fi, (pos,fi,plan[pos])
                plan[pos]["en"]=en_text(en if sep else MISSING[fi])
                plan[pos]["kind"]="extra";extra+=1
                assert plan[pos]["en"]
                pos+=1
    assert pos==chapters[31]["index"] and (core,extra)==(600,506)
    return plan,chapters

def src_plan(plan):
    return [{k:v for k,v in s.items() if k not in ("en","kind")} for s in plan]

def render(plan,chapters,part,old_dir,out):
    import numpy as np
    from supertonic import TTS
    original=src_plan(plan)
    first,end=boundaries(original,PARTS)[part]
    old=json.loads((old_dir/f"part-{part:02}.json").read_text())
    assert old["hash"]==SOURCE_HASH and (old["first"],old["end"])==(first,end)
    rate=old["rate"]
    data=subprocess.check_output(["ffmpeg","-v","error","-i",str(old_dir/f"part-{part:02}.flac"),"-f","s16le","-ac","1","-ar",str(rate),"-"])
    pcm=np.frombuffer(data,dtype="<i2")
    assert len(pcm)==old["samples"],(len(pcm),old["samples"])
    old_first={}
    for i in range(first,end):
        s=plan[i]
        if s["key"]: old_first.setdefault(s["key"],s["voice"])
    tts=TTS(auto_download=True)
    assert tts.sample_rate==rate
    styles={v:tts.get_voice_style(voice_name=v) for v in (MALE,FEMALE)}
    def synth(text,voice,lang):
        wav,duration=tts.synthesize(text=pronounce(text),voice_style=styles[voice],lang=lang,total_steps=12,speed=1.0,max_chunk_length=250,silence_duration=.22)
        x=np.asarray(wav,dtype=np.float32).reshape(-1)
        actual=float(np.asarray(duration).reshape(-1)[0])
        x=x[:min(len(x),max(1,int(actual*rate)))]
        assert len(x)>rate*.08 and np.all(np.isfinite(x)) and np.max(np.abs(x))>.001,(text,lang)
        fade=min(int(rate*.004),len(x)//2)
        if fade:
            ramp=np.linspace(0,1,fade,dtype=np.float32)
            x=x.copy(); x[:fade]*=ramp;x[-fade:]*=ramp[::-1]
        return (np.clip(x,-1,1)*32767).astype("<i2")
    known=old["cues"]
    counts=Counter()
    en_cache={}
    timings=[]
    chapter_by_index={c["index"]:c["label"] for c in chapters}
    samples=0
    out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        wavpath=Path(td)/"course.wav"
        with wave.open(str(wavpath),"wb") as f:
            f.setnchannels(1);f.setsampwidth(2);f.setframerate(rate)
            def write(x,pause):
                nonlocal samples
                f.writeframesraw(x.tobytes())
                samples+=len(x)
                z=round(rate*pause)
                f.writeframesraw(b"\0\0"*z)
                samples+=z
            for i in range(first,end):
                s=plan[i]
                if i in chapter_by_index:
                    timings.append({"label":chapter_by_index[i],"start":samples/rate})
                key=s["key"]
                if key in known and old_first.get(key)==s["voice"]:
                    a,b=known[key]; fi=pcm[round(a*rate):round(b*rate)]
                    assert len(fi)>rate*.08
                    counts["reused_finnish"]+=1
                else:
                    fi=synth(s["text"],s["voice"],"fi")
                    counts["new_finnish"]+=1
                if "en" in s:
                    # A separate English synthesis call, never a Finnish-locale reading of English.
                    en=s["en"]
                    if en not in en_cache: en_cache[en]=synth(en,FEMALE,"en")
                    english=en_cache[en]
                    # exact Fi / En / Fi / En with breathing room to recall the answer
                    write(fi,.46);write(english,.64);write(fi,.46);write(english,.78)
                    counts[s["kind"]]+=1;counts["english_utterances"]+=2
                else:
                    write(fi,s["pause"])
                if (i-first+1)%25==0:
                    print(f"Part {part}: {i-first+1}/{end-first}, {samples/rate/60:.1f} minutes, {dict(counts)}",flush=True)
        dest=out/f"memory-{part:02}.flac"
        subprocess.run(["ffmpeg","-v","error","-y","-i",str(wavpath),"-c:a","flac","-compression_level","5",str(dest)],check=True)
    (out/f"memory-{part:02}.json").write_text(json.dumps({"part":part,"hash":plan_hash(plan),"rate":rate,"samples":samples,"chapters":timings,"counts":dict(counts)},ensure_ascii=False))
    print(f"Verified part {part}: {samples/rate/60:.2f} minutes, {dict(counts)}",flush=True)

def encode(inputs,dest,title,expected):
    with tempfile.TemporaryDirectory() as td:
        listing=Path(td)/"concat.txt"
        listing.write_text("".join(f"file '{p.resolve()}'\n" for p in inputs))
        subprocess.run(["ffmpeg","-v","error","-y","-f","concat","-safe","0","-i",str(listing),
                        "-af","highpass=f=55,loudnorm=I=-18:TP=-1.5:LRA=7","-c:a","libmp3lame","-b:a","128k","-ar","44100","-ac","1","-metadata",f"title={title}","-metadata","artist=Suomi Finnish Study",str(dest)],check=True)
    duration=float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",str(dest)]))
    assert abs(duration-expected)<1,(duration,expected)
    subprocess.run(["ffmpeg","-v","error","-i",str(dest),"-f","null","-"],check=True)
    return round(duration,3)

def assemble(plan,chapters,input_dir,out,release_dir):
    counts=Counter()
    files=[]
    offsets=[]
    timings=[]
    seconds=0
    for p in range(PARTS):
        d=json.loads((input_dir/f"memory-{p:02}.json").read_text())
        assert d["part"]==p and d["hash"]==plan_hash(plan) and d["samples"]>0
        duration=d["samples"]/d["rate"]
        offsets.append((seconds,duration))
        timings.extend({"label":x["label"],"start":round(seconds+x["start"],3)} for x in d["chapters"])
        seconds+=duration
        files.append(input_dir/f"memory-{p:02}.flac")
        counts.update(d["counts"])
    assert len(timings)==37 and counts["core"]==600 and counts["extra"]==506 and counts["english_utterances"]==2212
    assert counts["reused_finnish"]+counts["new_finnish"]==len(plan)
    out.mkdir(parents=True,exist_ok=True);release_dir.mkdir(parents=True,exist_ok=True)
    version="memory-"+plan_hash(plan)[:12]
    full=release_dir/"suomi-bilingual-memory.mp3"
    length=encode(files,full,"Suomi • Finnish and English memory practice",seconds)
    # Same-origin fallback: a few high-quality, sequential files with safe repo file size.
    groups=[];start=0;duration=0
    for i,(_,d) in enumerate(offsets):
        if i>start and (duration+d)*16000>86_000_000:
            groups.append((start,i,duration));start=i;duration=0
        duration+=d
    groups.append((start,len(files),duration))
    tracks=[]
    for n,(a,b,d) in enumerate(groups,1):
        path=out/f"{version}-{n:02}.mp3"
        actual=encode(files[a:b],path,f"Suomi • Finnish and English, part {n}",d)
        assert path.stat().st_size<95_000_000
        tracks.append({"url":f"audio/{path.name}","duration":actual,"start":round(offsets[a][0],3)})
    manifest={"version":version,"duration":length,"bitrateKbps":128,"bytes":full.stat().st_size,
              "voice":"Supertonic 3: Finnish M1/F3, English F3 with en locale","chapters":timings,
              "tracks":tracks,"counts":dict(counts),
              "fullUrl":f"https://github.com/yuchaochien/YKI-study/releases/download/{version}/{full.name}"}
    (out/"bilingual-memory.json").write_text(json.dumps(manifest,ensure_ascii=False,separators=(",",":")))
    print(json.dumps(manifest,ensure_ascii=False),flush=True)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--part",type=int);p.add_argument("--old",type=Path);p.add_argument("--input",type=Path)
    p.add_argument("--out",type=Path,required=True);p.add_argument("--release",type=Path)
    p.add_argument("--plan-only",action="store_true")
    args=p.parse_args()
    source=(ROOT/"suomi_yki.html").read_text(encoding="utf-8")
    plan,chapters=bilingual_plan(source)
    print(f"{len(plan)} Finnish segments, {sum('en' in s for s in plan)} English pairs, {len(chapters)} chapters, version {plan_hash(plan)}",flush=True)
    if args.plan_only: return
    if args.part is not None: render(plan,chapters,args.part,args.old,args.out)
    else: assemble(plan,chapters,args.input,args.out,args.release)
if __name__=="__main__": main()
