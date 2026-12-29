#!/usr/bin/env python3
"""Compare two clearer Finnish voices without replacing the course audio."""
import json, subprocess, tempfile, wave
from pathlib import Path
import numpy as np
from supertonic import TTS
from build_audio import read_constant, spoken

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT/"suomi_yki.html").read_text(encoding="utf-8")
units = read_constant(source, "units")
vocab = next(u for u in units if "cards" in u)
# Include actual isolated vocabulary, example sentences, and complete thoughts.
segments = [
    (spoken(vocab["cards"][5][0]) + ".", .45),
    (spoken(vocab["cards"][5][2]), .65),
    (spoken(vocab["cards"][11][0]) + ".", .45),
    (spoken(vocab["cards"][11][2]), .7),
    (spoken(vocab["story"]), .2),
]
out = ROOT/"audio"
out.mkdir(exist_ok=True)
tts = TTS(auto_download=True)
rate = int(tts.sample_rate)
for voice in ("M1", "F3"):
    style = tts.get_voice_style(voice_name=voice)
    with tempfile.TemporaryDirectory() as temp:
        wavpath=Path(temp)/"sample.wav"
        with wave.open(str(wavpath),"wb") as f:
            f.setnchannels(1); f.setsampwidth(2); f.setframerate(rate)
            for t,pause in segments:
                wav, duration = tts.synthesize(text=t,voice_style=style,lang="fi",total_steps=12,speed=1.0,max_chunk_length=250,silence_duration=.22)
                x=np.asarray(wav,dtype=np.float32).reshape(-1)
                actual=float(np.asarray(duration).reshape(-1)[0])
                x=x[:min(len(x),max(1,int(actual*rate)))]
                assert len(x)>rate*.1 and np.max(np.abs(x))>.001, (voice,t)
                f.writeframesraw((np.clip(x,-1,1)*32767).astype("<i2").tobytes())
                f.writeframesraw(b"\0\0"*int(rate*pause))
        dest=out/f"voice-preview-{voice.lower()}.mp3"
        subprocess.run(["ffmpeg","-v","error","-y","-i",str(wavpath),"-af","highpass=f=55,loudnorm=I=-18:TP=-1.5:LRA=7","-c:a","libmp3lame","-b:a","128k","-ar","44100","-ac","1",str(dest)],check=True)
        duration=float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",str(dest)]))
        assert 10<duration<150,(voice,duration)
        subprocess.run(["ffmpeg","-v","error","-i",str(dest),"-f","null","-"],check=True)
        print(f"Verified {voice}: {duration:.1f} sec, {dest.stat().st_size} bytes",flush=True)
