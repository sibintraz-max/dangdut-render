#!/usr/bin/env python3
import subprocess,sys
import numpy as np
from PIL import Image,ImageDraw,ImageFilter
audio,out,color=sys.argv[1],sys.argv[2],sys.argv[3]
COL=(255,255,255) if color=='white' else (255,225,0)
sr=22050
raw=subprocess.check_output(['ffmpeg','-v','error','-i',audio,'-ac','1','-ar',str(sr),'-f','s16le','-'])
a=np.frombuffer(raw,dtype=np.int16).astype(np.float32)/32768
dur=len(a)/sr; FPS=12; N=int(dur*FPS)
NB=26; edges=np.geomspace(60,8000,NB+1); freqs=np.fft.rfftfreq(2048,1/sr)
masks=[(freqs>=edges[b])&(freqs<edges[b+1]) for b in range(NB)]
win=np.hanning(2048).astype(np.float32)
spec=np.zeros((N,NB),np.float32); prev=np.zeros(NB,np.float32)
for i in range(N):
    c=int(i*sr/FPS); seg=a[max(0,c-1024):c+1024]
    if len(seg)<2048: seg=np.pad(seg,(0,2048-len(seg)))
    mag=np.abs(np.fft.rfft(seg*win))
    vals=np.array([mag[m].mean() if m.any() else 0 for m in masks],np.float32)
    vals=np.clip(np.log1p(vals*1.5)/4.5,0,1)**1.8
    prev=np.maximum(vals,prev*0.86); spec[i]=prev*0.65+vals*0.35
W,H=320,56
cmd=['ffmpeg','-y','-v','error','-f','rawvideo','-pix_fmt','rgba','-s',f'{W}x{H}','-r',str(FPS),'-i','-',
     '-c:v','prores_ks','-profile:v','4444','-pix_fmt','yuva444p10le',out]
p=subprocess.Popen(cmd,stdin=subprocess.PIPE)
for i in range(N):
    img=Image.new('RGBA',(W,H),(0,0,0,0)); glow=Image.new('RGBA',(W,H),(0,0,0,0))
    gd=ImageDraw.Draw(glow); d=ImageDraw.Draw(img)
    for b,v in enumerate(spec[i]):
        x=int(6+b*11.6); hgt=int(max(7,min(45,7+float(v)*38)))
        gd.rounded_rectangle([x,50-hgt,x+6,50],radius=2.5,fill=COL+(64,))
        d.rounded_rectangle([x,50-hgt,x+6,50],radius=2.5,fill=COL+(128,))
    glow.alpha_composite(img)
    p.stdin.write(glow.tobytes())
p.stdin.close(); p.wait(); print(out,'dur',round(dur,1),'rc',p.returncode)
