import argparse,json
from collections import Counter
from pathlib import Path
from build_bilingual_audio import bilingual_plan,plan_hash,encode,PARTS,ROOT
p=argparse.ArgumentParser();p.add_argument('--source',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--group',type=int);p.add_argument('--manifest',action='store_true');a=p.parse_args()
plan,chapters=bilingual_plan((ROOT/'suomi_yki.html').read_text())
h=plan_hash(plan);version='memory-'+h[:12]
ds=[json.loads((a.source/f'memory-{i:02}.json').read_text()) for i in range(PARTS)]
assert all(d['part']==i and d['hash']==h for i,d in enumerate(ds))
a.out.mkdir(parents=True,exist_ok=True)
if a.group is not None:
    g=a.group;first=g*3;last=first+3
    seconds=sum(d['samples']/d['rate'] for d in ds[first:last])
    dest=a.out/f'{version}-{g+1:02}.mp3'
    n=encode([a.source/f'memory-{i:02}.flac' for i in range(first,last)],dest,f'Suomi • Finnish and English, part {g+1}',seconds)
    assert dest.stat().st_size<95_000_000
    (a.out/f'track-{g:02}.json').write_text(json.dumps({'url':f'audio/{dest.name}','duration':n,'group':g}))
    print(f'Verified track {g+1}: {n/60:.2f} minutes',flush=True)
else:
    counts=Counter();times=[];tracks=[];elapsed=0.
    for i,d in enumerate(ds):
        if i%3==0:
            track=json.loads((a.out/f'track-{i//3:02}.json').read_text())
            assert track.pop('group')==i//3
            track['start']=round(elapsed,3);tracks.append(track)
        times.extend({'label':c['label'],'start':round(elapsed+c['start'],3)} for c in d['chapters'])
        counts.update(d['counts']);elapsed+=d['samples']/d['rate']
    assert len(times)==37 and counts['core']==600 and counts['extra']==506 and counts['english_utterances']==2212
    m={'version':version,'duration':round(elapsed,3),'bitrateKbps':128,'bytes':sum((a.out/Path(t['url']).name).stat().st_size for t in tracks),'voice':'Supertonic 3: Finnish M1/F3, English F3 with en locale','chapters':times,'tracks':tracks,'counts':counts,'fullUrl':''}
    (a.out/'bilingual-memory.json').write_text(json.dumps(m,ensure_ascii=False,separators=(',',':')))
    print(json.dumps(m,ensure_ascii=False),flush=True)
