#!/usr/bin/env python3
"""Recover exact vocabulary timestamps from the already-rendered lossless audio.
No synthesis and no changes to the MP3s: the same Finnish waveform occurs twice
in each bilingual pair, making matching and the English length independently verifiable.
"""
import argparse,json,re,subprocess
from pathlib import Path
from build_audio import ROOT,read_constant,clean
from build_bilingual_audio import bilingual_plan,src_plan,PARTS,SOURCE_HASH
from build_two_voice_audio import boundaries,plan_hash

def labels_for(s,plan,chapters):
    labels={}
    def tag(i,title,detail):
        assert i not in labels
        labels[i]=(title,detail)
    personal=read_constant(s,"personalData")
    pos=0
    tag(pos,"Unit 00","Introduction");pos+=1
    tag(pos,"Unit 00","Personal introduction");pos+=1
    for i,q in enumerate(personal[2],1):
        assert plan[pos]["key"]==clean(q[0])
        tag(pos,f"Unit 00 · Q&A {i:02}/10","Question");pos+=1
        assert plan[pos]["key"]==clean(q[2])
        tag(pos,f"Unit 00 · Q&A {i:02}/10","Answer");pos+=1
    units=read_constant(s,"units")
    for i,u in enumerate((u for u in units if "cards" in u),1):
        assert pos==chapters[i]["index"]
        unit=f"Unit {i:02}"
        tag(pos,unit,"Unit introduction");pos+=1
        assert plan[pos]["key"]==clean(u["story"])
        tag(pos,unit,"Mini reading");pos+=1
        for n,p in enumerate(u["cards"],1):
            title=f"{unit} · Vocabulary {n:02}/{len(u['cards'])}"
            assert plan[pos]["key"]==clean(p[0])
            tag(pos,title,clean(p[0]));pos+=1
            assert plan[pos]["key"]==clean(p[2])
            tag(pos,title,f"Example · {clean(p[0])}");pos+=1
            for line in p[4].splitlines():
                line=re.sub(r"^\s*Extra:\s*","",line,flags=re.I)
                term=clean(line.partition("=")[0])
                if not term: continue
                assert plan[pos]["key"]==term
                tag(pos,title,f"Extra · {term}");pos+=1
    for i,u in enumerate((u for u in units if "articles" in u),1):
        assert pos==chapters[30+i]["index"]
        tag(pos,f"Reading · Set {i}","Introduction");pos+=1
        for j,a in enumerate(u["articles"],1):
            title=f"Reading · Set {i} · Article {j}/{len(u['articles'])}"
            tag(pos,title,"Article introduction");pos+=1
            assert plan[pos]["key"]==clean(a)
            tag(pos,title,"Article");pos+=1
            for k,p in enumerate((u.get("patterns") or [[] for _ in u["articles"]])[j-1],1):
                if not clean(p[0]):continue
                assert plan[pos]["key"]==clean(p[0])
                tag(pos,title,f"Pattern {k} · {clean(p[0])}");pos+=1
    assert len(labels)==len(plan)==pos
    return labels

def decode(path,rate):
    return subprocess.check_output(["ffmpeg","-v","error","-i",str(path),"-f","s16le","-ac","1","-ar",str(rate),"-"])

def locate(mem,clip,lower,limit=None):
    """Locate an exact PCM sample sequence; even byte offsets are required."""
    assert len(clip)>256 and len(clip)%2==0
    if mem[lower:lower+len(clip)]==clip: return lower
    # Select a mid-clip anchor; verify the entire waveform to rule out false matches.
    anchor_offset=(len(clip)//3)//2*2
    anchor=clip[anchor_offset:anchor_offset+min(4096,len(clip)-anchor_offset)]
    at=lower+anchor_offset
    last=(limit if limit is not None else len(mem))+anchor_offset+len(anchor)
    while True:
        hit=mem.find(anchor,at,min(last,len(mem)))
        if hit<0:raise ValueError(f"Missing exact waveform after sample {lower//2}")
        start=hit-anchor_offset
        if start%2==0 and mem[start:start+len(clip)]==clip:return start
        at=hit+1

def recover_part(plan,chapters,part,old_dir,memory_dir):
    old=json.loads((old_dir/f"part-{part:02}.json").read_text())
    new=json.loads((memory_dir/f"memory-{part:02}.json").read_text())
    original=src_plan(plan)
    first,end=boundaries(original,PARTS)[part]
    assert old["hash"]==SOURCE_HASH and new["hash"]==plan_hash(plan)
    assert (old["first"],old["end"])==(first,end)
    rate=old["rate"]
    assert new["rate"]==rate
    oldpcm=decode(old_dir/f"part-{part:02}.flac",rate)
    mem=decode(memory_dir/f"memory-{part:02}.flac",rate)
    assert len(oldpcm)==old["samples"]*2 and len(mem)==new["samples"]*2
    old_first={}
    for i in range(first,end):
        s=plan[i]
        if s["key"]: old_first.setdefault(s["key"],s["voice"])
    by_chapter={c["label"]:round(c["start"]*rate)*2 for c in new["chapters"]}
    chapter_indices={c["index"]:c["label"] for c in chapters if first<=c["index"]<end}
    cursor=0;marks=[];missing=0;repeats=0;unknown_before=False
    for i in range(first,end):
        seg=plan[i];key=seg["key"]
        # All vocabulary entries and examples were reused losslessly; headings were re-rendered.
        if key in old["cues"] and old_first.get(key)==seg["voice"]:
            a,b=old["cues"][key]
            fi=oldpcm[round(a*rate)*2:round(b*rate)*2]
            start=locate(mem,fi,cursor,cursor+rate*2*45)
            if not unknown_before:assert start==cursor,(part,i,start,cursor)
            marks.append((i,start//2))
            cursor=start+len(fi)
            if "en" in seg:
                p1,p2,p3,p4=[round(rate*t)*2 for t in (.46,.64,.46,.78)]
                english_start=cursor+p1
                second=locate(mem,fi,english_start+p2,english_start+p2+rate*2*35)
                english_len=second-p2-english_start
                assert english_len>rate*.08*2,(i,english_len)
                english=mem[english_start:english_start+english_len]
                en2=second+len(fi)+p3
                assert mem[en2:en2+english_len]==english,(part,i,"English repetition mismatch")
                for pa,pb in ((cursor,english_start),(english_start+english_len,second),(second+len(fi),en2),(en2+english_len,en2+english_len+p4)):
                    assert not any(mem[pa:pb]),(i,"Unexpected audio in scheduled pause")
                cursor=en2+english_len+p4
                repeats+=1
            else:
                cursor+=round(rate*seg["pause"])*2
            unknown_before=False
        else:
            assert "en" not in seg and not key,(part,i,seg)
            missing+=1
            if i in chapter_indices:
                start=by_chapter[chapter_indices[i]]
                assert start>=cursor
                marks.append((i,start//2));cursor=start
            elif not unknown_before:
                # The title starts immediately after the preceding exact clip.
                marks.append((i,cursor//2))
            # Consecutive generated headings have no exact internal boundary;
            # the article itself has an exact matched start.
            unknown_before=True
    assert not unknown_before and cursor==len(mem),(part,cursor,len(mem))
    assert repeats==new["counts"].get("core",0)+new["counts"].get("extra",0)
    assert missing==new["counts"].get("new_finnish",0)
    print(f"Part {part}: {repeats} verified bilingual repetitions; {len(marks)} cue points",flush=True)
    return rate,new["samples"],marks

def main():
    p=argparse.ArgumentParser();p.add_argument("--old",type=Path,required=True);p.add_argument("--memory",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    source=(ROOT/"suomi_yki.html").read_text();plan,chapters=bilingual_plan(source);labels=labels_for(source,plan,chapters)
    manifest=json.loads((ROOT/"audio/bilingual-memory.json").read_text())
    markers=[];elapsed=0.
    for part in range(PARTS):
        rate,samples,marks=recover_part(plan,chapters,part,a.old,a.memory)
        for idx,offset in marks:
            title,detail=labels[idx]
            markers.append([round(elapsed+offset/rate,3),title,detail])
        elapsed+=samples/rate
    assert abs(elapsed-manifest["duration"])<1
    assert len(markers)>1800 and all(a[0]<b[0] for a,b in zip(markers,markers[1:]))
    assert sum(" · Vocabulary " in m[1] and not m[2].startswith(("Example ·","Extra ·")) for m in markers)==600
    assert sum(m[2].startswith("Extra ·") for m in markers)==506
    assert sum(m[2].startswith("Example ·") for m in markers)==600
    out={"version":manifest["version"],"duration":round(elapsed,3),"markers":markers,"chapters":manifest["chapters"]}
    a.out.parent.mkdir(parents=True,exist_ok=True)
    a.out.write_text(json.dumps(out,ensure_ascii=False,separators=(",",":")),encoding="utf-8")
    print(f"Verified {len(markers)} timestamped segments, {elapsed:.3f}s.",flush=True)
if __name__=="__main__":main()
