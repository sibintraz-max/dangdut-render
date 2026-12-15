#!/usr/bin/env python3
"""Render 32s seamless scene loop replicating v11 lock, slow camera.
Usage: render_loop.py config.json scene_index output.mp4 [seconds]
Rain layers: $RAIN_DIR/rain-outside.raw and rain-glass.raw (see prep_rain.py).
config: {scenes:[{fg,bg,lamp:[fx,fy],cup:[fx,fy]|null,focusA:[x,y],focusB:[x,y],seed,flip_bg}]}
"""
import subprocess, math, random, json, sys, os
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageChops, ImageEnhance

W,H,FPS,LOOP=960,540,24,32.0  # composite 540p, lanczos to 720p in ffmpeg; text/spectrum sharp later
SKILL_DIR=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAIN_DIR=os.environ.get('RAIN_DIR',os.path.join(SKILL_DIR,'assets','rain'))
cfg=json.load(open(sys.argv[1])); sc=cfg['scenes'][int(sys.argv[2])]; OUT=sys.argv[3]
SECONDS=float(sys.argv[4]) if len(sys.argv)>4 else LOOP
random.seed(sc.get('seed',5)); np.random.seed(sc.get('seed',5))

def load_fg(path):
    img=Image.open(path).convert('RGB'); w,h=img.size
    th=w*9//16
    if h>th: img=img.crop((0,(h-th)//2,w,(h-th)//2+th))
    elif h<th:
        tw=h*16//9; img=img.crop(((w-tw)//2,0,(w-tw)//2+tw,h))
    arr=np.array(img.resize((1920,1080),Image.LANCZOS)).astype(np.float32)
    r,g,b=arr[...,0],arr[...,1],arr[...,2]
    dom=g-np.maximum(r,b)
    alpha=255-np.clip((dom-28)/95,0,1)*255
    spill=np.clip((dom-10)/120,0,1)
    arr[...,1]=g*(1-spill)+np.maximum(r,b)*spill
    rgba=np.dstack([arr,alpha]).astype(np.uint8)
    FG_W,FG_H=1536,864
    fg=Image.fromarray(rgba,'RGBA').resize((FG_W,FG_H),Image.LANCZOS)
    mask=Image.fromarray((255-alpha).astype(np.uint8),'L').resize((FG_W,FG_H),Image.LANCZOS)
    mask=mask.filter(ImageFilter.GaussianBlur(1.2))
    fg.putalpha(ImageChops.invert(mask))
    return fg,mask
fg,win_mask=load_fg(sc['fg']); FG_W,FG_H=1536,864
green_frac=float((np.array(win_mask)>128).mean())
print('window(green) fraction',round(green_frac,3),flush=True)

bg_src=Image.open(sc['bg']).convert('RGB'); bw,bh=bg_src.size
if sc.get('bg_crop_frame'): bg_src=bg_src.crop((int(bw*0.115),int(bh*0.055),int(bw*0.885),int(bh*0.945)))
else:
    th=bw*9//16
    if bh>th: bg_src=bg_src.crop((0,(bh-th)//2,bw,(bh-th)//2+th))
bg=bg_src.resize((1664,936),Image.LANCZOS)
if sc.get('flip_bg'): bg=bg.transpose(Image.FLIP_LEFT_RIGHT)
bg=ImageEnhance.Brightness(bg).enhance(sc.get('bg_bright',0.88))
bg=ImageEnhance.Color(bg).enhance(sc.get('bg_sat',1.0))

_rain_out=np.memmap(os.path.join(RAIN_DIR,'rain-outside.raw'),dtype=np.uint8,mode='r').reshape(-1,540,960)
_rain_glass=np.memmap(os.path.join(RAIN_DIR,'rain-glass.raw'),dtype=np.uint8,mode='r').reshape(-1,540,960)
def footage(arr,t):
    fade=48; L=len(arr)-fade; pos=int(t*24)%L
    if pos<fade:
        a=pos/fade; return arr[pos].astype(np.float32)*a+arr[pos+L].astype(np.float32)*(1-a)
    return arr[pos].astype(np.float32)
def tinted(luma,rgb,strength):
    rgba=np.empty(luma.shape+(4,),np.uint8)
    rgba[...,0],rgba[...,1],rgba[...,2]=rgb
    rgba[...,3]=np.clip(luma*strength,0,255).astype(np.uint8)
    return Image.fromarray(rgba,'RGBA')
def crop_resize(img,cw,ch,cx,cy):
    x0=max(0,min(img.width-cw,cx-cw/2)); y0=max(0,min(img.height-ch,cy-ch/2))
    return img.crop((int(x0),int(y0),int(x0+cw),int(y0+ch))).resize((W,H),Image.BILINEAR),x0,y0

def tint_crop(luma,rgb,strength,cw,ch,cx,cy):
    x0=int(max(0,min(960-cw,cx-cw/2))); y0=int(max(0,min(540-ch,cy-ch/2)))
    crop=luma[y0:y0+int(ch),x0:x0+int(cw)].astype(np.float32)
    rgba=np.empty(crop.shape+(4,),np.uint8)
    rgba[...,0],rgba[...,1],rgba[...,2]=rgb
    rgba[...,3]=np.clip(crop*strength,0,255).astype(np.uint8)
    return Image.fromarray(rgba,'RGBA').resize((W,H),Image.BILINEAR)
def rain_combined(t,cw,ch,cx,cy):
    x0=int(max(0,min(960-cw,cx-cw/2))); y0=int(max(0,min(540-ch,cy-ch/2)))
    a1=footage(_rain_out,t)[y0:y0+int(ch),x0:x0+int(cw)].astype(np.float32)*0.85
    a2=np.fliplr(footage(_rain_out,t+7.3))[y0:y0+int(ch),x0:x0+int(cw)].astype(np.float32)*0.60
    alpha=np.clip(a1+a2*(1-np.clip(a1,0,255)/255),0,255)
    rgba=np.empty(alpha.shape+(4,),np.uint8)
    rgba[...,0],rgba[...,1],rgba[...,2]=(192,216,242)
    rgba[...,3]=alpha.astype(np.uint8)
    return Image.fromarray(rgba,'RGBA').resize((W,H),Image.BILINEAR)
def flicker(t):
    tt=t%10
    f=0.85+0.08*math.sin(2*math.pi*3*tt)+0.05*math.sin(2*math.pi*7*tt+1.3)+0.03*math.sin(2*math.pi*13*tt+4.1)
    for c in (2.3,5.7,8.9):
        d=min(abs(tt-c),10-abs(tt-c)); f-=0.20*math.exp(-(d**2)/(2*0.09**2))
    return max(0.58,min(1.05,f))
def glow_sprite(size):
    y,x=np.mgrid[0:size,0:size].astype(np.float32)
    rr=np.sqrt(((x-size/2)/(size/2))**2+((y-size/2)/(size/2))**2)
    a=np.clip(1-rr,0,1)**2.1
    rgba=np.zeros((size,size,4),np.uint8); rgba[...,0]=255;rgba[...,1]=178;rgba[...,2]=90
    rgba[...,3]=(a*130).astype(np.uint8); return Image.fromarray(rgba,'RGBA')
GLOWS={s:glow_sprite(s) for s in (255,315,375,435,495,555)}
def paste_alpha(base,img,xy,scale=1.0):
    if scale!=1.0:
        img=img.copy(); img.putalpha(img.split()[3].point(lambda v:int(v*scale)))
    base.paste(img,(int(xy[0]),int(xy[1])),img)

LT=10
parts=[dict(x=random.uniform(0,320),y=random.uniform(0,180),r=random.uniform(1,5),
    ax=random.uniform(3,12),ay=random.uniform(3,14),cx=random.choice([1,2]),
    cy=random.choice([1,2]),ph=random.uniform(0,6.28),alpha=random.uniform(10,38)) for _ in range(50)]
def particle_layer(t):
    img=Image.new('RGBA',(320,180),(0,0,0,0)); d=ImageDraw.Draw(img)
    for p in parts:
        x=p['x']+p['ax']*math.sin(2*math.pi*p['cx']*t/LT+p['ph'])
        y=p['y']+p['ay']*math.sin(2*math.pi*p['cy']*t/LT+p['ph']*1.7)
        a=int(p['alpha']*(0.55+0.45*math.sin(2*math.pi*2*t/LT+p['ph']))); r=p['r']
        d.ellipse([x-r,y-r,x+r,y+r],fill=(255,200,126,a))
    return img.resize((W,H),Image.BILINEAR)

steam_parts=[dict(ph=random.random(),off=random.uniform(-14,14),curl=random.uniform(14,44),
    freq=random.uniform(2.2,3.6),size=random.uniform(0.75,1.3),life=random.uniform(4.5,7.0)) for _ in range(110)]
def steam_wisp(t):
    w,h=260,340; img=Image.new('RGBA',(w,h),(0,0,0,0)); d=ImageDraw.Draw(img)
    for p in steam_parts:
        u=((t/p['life'])+p['ph'])%1.0; y=h-14-u*(h-50)
        x=w/2+p['off']*(1-u*0.4)+p['curl']*math.sin(u*p['freq']*2*math.pi+p['ph']*6.28)*(0.25+u)
        r=(9+46*u)*p['size']; alpha=int(92*(math.sin(math.pi*u)**1.4))
        if alpha<2: continue
        d.ellipse([x-r,y-r*1.25,x+r,y+r*1.25],fill=(int(250-28*u),int(238-30*u),int(222-8*u),alpha))
    img=img.filter(ImageFilter.GaussianBlur(11))
    core=Image.new('RGBA',(w,h),(0,0,0,0)); cd=ImageDraw.Draw(core)
    for p in steam_parts[::2]:
        u=((t/p['life'])+p['ph'])%1.0; y=h-14-u*(h-60)
        x=w/2+p['off']*(1-u*0.4)+p['curl']*0.8*math.sin(u*p['freq']*2*math.pi+p['ph']*6.28)*(0.25+u)
        r=(4+20*u)*p['size']; alpha=int(74*(math.sin(math.pi*u)**1.6))
        if alpha<2: continue
        cd.ellipse([x-r,y-r*1.3,x+r,y+r*1.3],fill=(252,244,230,alpha))
    img.alpha_composite(core.filter(ImageFilter.GaussianBlur(6)))
    return img.resize((65,85),Image.BILINEAR)  # 1/3 of v7 size, at 540p composite
STEAM=[steam_wisp(i/12) for i in range(96)]  # 8s cycle
PARTICLES=[particle_layer(i/12) for i in range(120)]  # 10s cycle
GLOWV={}
for _sz,_im in GLOWS.items():
    for _lv in range(21):
        _g=_im.copy(); _sc=0.38+0.62*(_lv/20)
        _g.putalpha(_g.split()[3].point(lambda v,sc=_sc:int(v*sc)))
        GLOWV[(_sz,_lv)]=_g

def smooth(u): return u*u*(3-2*u)
FA=sc.get('focusA',[0.30,0.57]); FB=sc.get('focusB',[0.63,0.47])
# Kamera PELAN (instruksi Risetin 2026-12-14 22:04): zoom & pan jauh lebih lambat/halus dari v11
FA=[0.5+(FA[0]-0.5)*0.35,0.5+(FA[1]-0.5)*0.35]; FB=[0.5+(FB[0]-0.5)*0.35,0.5+(FB[1]-0.5)*0.35]
KEYS=[(0,1.02,.50,.50),(16,1.09,FA[0],FA[1]),(32,1.02,.50,.50)]
def camera(t):
    tt=t%LOOP
    for i in range(len(KEYS)-1):
        t0,z0,x0,y0=KEYS[i]; t1,z1,x1,y1=KEYS[i+1]
        if t0<=tt<=t1:
            u=smooth((tt-t0)/(t1-t0)); return z0+(z1-z0)*u,x0+(x1-x0)*u,y0+(y1-y0)*u
    return 1.03,.5,.5
def lightning(t):
    tt=t%LOOP; f=0.0
    for c,a in [(7.20,1.0),(7.38,0.55),(21.50,0.8),(21.66,0.42),(29.40,0.7),(29.56,0.4)]:
        f+=a*math.exp(-((tt-c)**2)/(2*0.055**2))
    f=min(1.0,f)
    if f<0.02: return None
    img=Image.new('RGBA',(W,H),(186,208,255,int(96*f))); d=ImageDraw.Draw(img)
    pts=[(758,30),(731,113),(754,116),(716,225),(739,229),(705,323)]
    d.line(pts,fill=(235,244,255,int(170*f)),width=3); d.line(pts,fill=(255,255,255,int(220*f)),width=1)
    return img.filter(ImageFilter.GaussianBlur(1.2))

LAMP=sc.get('lamp'); CUP=sc.get('cup')
def render(t):
    zoom,fx,fy=camera(t); bzoom=1+(zoom-1)*0.45
    bcw,bch=1664/bzoom,936/bzoom
    bcx,bcy=(0.5+(fx-0.5)*0.35)*1664,(0.5+(fy-0.5)*0.35)*936
    frame,_,_=crop_resize(bg,bcw,bch,bcx,bcy); frame=frame.convert('RGBA')
    # outside rain in bg coords (parallax): crop equivalent region of 960x540 pattern
    rcw,rch=960/bzoom,540/bzoom; rcx,rcy=bcx/1664*960,bcy/936*540
    frame.alpha_composite(rain_combined(t,rcw,rch,rcx,rcy))
    lt=lightning(t)
    if lt is not None: frame.alpha_composite(lt)
    cw,ch=FG_W/zoom,FG_H/zoom; cx,cy=fx*FG_W,fy*FG_H
    fg_frame,x0,y0=crop_resize(fg,cw,ch,cx,cy)
    mask_screen,_,_=crop_resize(win_mask,cw,ch,cx,cy)
    gcw,gch=960/zoom,540/zoom; gcx,gcy=fx*960,fy*540
    glass=tint_crop(footage(_rain_glass,t+3.0),(208,232,250),0.62,gcw,gch,gcx,gcy)
    glass.putalpha(ImageChops.multiply(glass.split()[3],mask_screen))
    frame.alpha_composite(glass)
    frame.alpha_composite(fg_frame)
    scale=W/cw
    def ts(p): return ((p[0]*FG_W-x0)*scale,(p[1]*FG_H-y0)*scale)
    if LAMP:
        fl=flicker(t); px,py=ts(LAMP)
        size=min(GLOWS,key=lambda s:abs(s-420*(0.86+0.26*fl)*scale))
        frame.paste(GLOWV[(size,int(round(fl*20)))],(int(px-size/2),int(py-size/2)),GLOWV[(size,int(round(fl*20)))])
    frame.alpha_composite(PARTICLES[int(t*12)%120])
    if CUP:
        cxp,cyp=ts(CUP); paste_alpha(frame,STEAM[int(t*12)%96],(cxp-32,cyp-81))
    return frame

cmd=['ffmpeg','-y','-v','error','-f','rawvideo','-pix_fmt','rgb24','-s',f'{W}x{H}','-r',str(FPS),'-i','-',
     '-vf','scale=1280:720:flags=lanczos,vignette=PI/5,noise=alls=3:allf=t,format=yuv420p','-c:v','libx264','-preset','faster','-crf','18','-threads','1','-r',str(FPS),OUT]
proc=subprocess.Popen(cmd,stdin=subprocess.PIPE)
N=int(SECONDS*FPS)
for f in range(N):
    t=f/FPS; img=render(t)
    if SECONDS>=LOOP and t>LOOP-2:  # seamless loop blend toward t-LOOP
        a=smooth((t-(LOOP-2))/2); other=render(t-LOOP)
        img=Image.blend(img,other,a)
    proc.stdin.write(img.convert('RGB').tobytes())
    if f%240==0: print(f'frame {f}/{N}',flush=True)
proc.stdin.close(); proc.wait(); print('done',OUT,proc.returncode)
