"""Install the memory playback controls while retaining the approved Finnish-only player."""
import json
from pathlib import Path
p=Path("suomi_yki.html")
s=p.read_text(encoding="utf-8")
m=json.loads(Path("audio/bilingual-memory.json").read_text())
assert 'id="memoryAll"' not in s
anchor='<button id="listenAll"'
assert s.count(anchor)==1
panel='''<button id="memoryAll" type="button" aria-controls="memoryPanel">▶ Listen all · Finnish + English</button><div id="memoryPanel" hidden><audio id="memoryAudio" controls preload="none" playsinline></audio><p id="memoryNote" role="status"></p><a id="memoryDownload" hidden>Download full MP3</a></div>'''
s=s.replace(anchor,panel+anchor)
s=s.replace('▶ Listen all · Kuuntele kaikki','▶ Finnish only · Vain suomeksi')
s=s.replace('</style>','#memoryAll{display:flex;align-items:center;justify-content:center;gap:8px;width:100%;background:var(--accent);color:#fff;border:0;min-height:54px;border-radius:16px;font-weight:750;font-size:17px;margin-top:14px;cursor:pointer}#listenAll{background:var(--card);color:var(--ink);border:1px solid var(--line);min-height:44px;font-size:15px;margin-top:8px}#memoryPanel{background:var(--card);border-radius:16px;padding:12px;margin-top:8px;border:1px solid var(--line)}#memoryPanel[hidden]{display:none}#memoryAudio{display:block;width:100%;height:44px}#memoryNote{margin:7px 0 0;font-size:13px;color:var(--muted)}#memoryDownload{font-size:13px;color:var(--ink)}#memoryDownload[hidden]{display:none}</style>',1)
s=s.replace("function stop(){stopSpeech();","function stop(){stopMemory();stopSpeech();",1)
s=s.replace("if(recordingMode==='all')stopSpeech();else stop()","if(recordingMode==='all'||memoryActive)stopSpeech();else stop()",1)
s=s.replace("function playAll(){stopSpeech();","function playAll(){stopMemory();stopSpeech();",1)
assert 'function stop(){stopMemory();' in s and 'function playAll(){stopMemory();' in s and '||memoryActive)' in s
js=r'''
const memoryConfig=MEMORY_CONFIG;
const memory=$('memoryAudio'),memoryAll=$('memoryAll'),memoryPanel=$('memoryPanel'),memoryNote=$('memoryNote'),memoryDownload=$('memoryDownload');
const memoryStartLabel='▶ Listen all · Finnish + English',memoryPauseLabel='Ⅱ Pause · Tauko';
let memoryActive=false,memoryTrack=-1,memoryFull=false,memoryReset=true,switchingMemory=false;
if(memoryConfig.fullUrl){memoryDownload.href=memoryConfig.fullUrl;memoryDownload.hidden=false;}
function memoryDuration(t){let n=Math.round(t/60);return Math.floor(n/60)+' h '+(n%60)+' min'}
function memoryStatus(){memoryNote.textContent=memoryFull?'Finnish → English · twice · '+memoryDuration(memoryConfig.duration):'Part '+(memoryTrack+1)+' / '+memoryConfig.tracks.length+' · automatically continues';}
function stopMemory(){memoryActive=false;memoryReset=true;memory.pause();try{memory.currentTime=0}catch(e){}memoryPanel.hidden=true;memoryAll.textContent=memoryStartLabel;memoryNote.textContent=''}
function memorySource(url){if(memory.getAttribute('src')!==url){memory.src=url;memory.load()}}
function memoryPlay(){let p=memory.play();if(p)p.catch(()=>{if(memoryActive&&!switchingMemory){memoryAll.textContent=memoryStartLabel;memoryNote.textContent='Tap Listen all again to continue playback.'}})}
function memoryUseTrack(i,start=0){memoryFull=false;memoryTrack=i;memorySource(memoryConfig.tracks[i].url);if(start>0){let seek=()=>{memory.currentTime=start};if(memory.readyState>=1)seek();else memory.addEventListener('loadedmetadata',seek,{once:true})}memoryStatus();memoryPlay()}
function memoryFallback(){if(!memoryActive||!memoryFull)return;switchingMemory=true;let t=memory.currentTime||0;let i=memoryConfig.tracks.findLastIndex?memoryConfig.tracks.findLastIndex(a=>a.start<=t):memoryConfig.tracks.reduce((n,a,j)=>a.start<=t?j:n,0);i=Math.max(0,i);memoryUseTrack(i,Math.max(0,t-memoryConfig.tracks[i].start));switchingMemory=false}
function playMemory(){
 if(memoryActive&&!memoryReset){if(memory.paused){memoryPlay()}else memory.pause();return}
 stop();memoryActive=true;memoryReset=false;memoryPanel.hidden=false;
 if(memoryConfig.fullUrl){memoryFull=true;memoryTrack=-1;memorySource(memoryConfig.fullUrl);memoryStatus();memoryPlay()}else memoryUseTrack(0);
 if('mediaSession'in navigator&&typeof MediaMetadata!=='undefined')navigator.mediaSession.metadata=new MediaMetadata({title:'Suomi · Finnish + English',artist:'Finnish YKI B1'});
}
memoryAll.onclick=playMemory;
memory.addEventListener('play',()=>{if(memoryActive){memoryAll.textContent=memoryPauseLabel;memoryStatus()}});
memory.addEventListener('pause',()=>{if(memoryActive)memoryAll.textContent=memoryStartLabel});
memory.addEventListener('error',()=>{if(!memoryActive)return;if(memoryFull){memoryFallback()}else{memoryAll.textContent=memoryStartLabel;memoryNote.textContent='Audio could not load. Tap Listen all to try again.'}});
memory.addEventListener('ended',()=>{if(!memoryActive)return;if(!memoryFull&&memoryTrack+1<memoryConfig.tracks.length){memoryUseTrack(memoryTrack+1);return}memoryActive=false;memoryReset=true;memoryAll.textContent=memoryStartLabel;memoryNote.textContent='All units completed. Hyvää työtä!'});
'''
# Inline only the fields needed during playback, so media starts directly within the tap gesture.
config={k:m[k] for k in ('duration','tracks','fullUrl')}
js=js.replace("MEMORY_CONFIG",json.dumps(config,ensure_ascii=False,separators=(",",":")))
s=s.replace("listenAll.onclick=playAll;","listenAll.onclick=playAll;\n"+js,1)
assert s.count('const memoryConfig=')==1 and s.count('id="memoryAll"')==1
p.write_text(s,encoding="utf-8")
