"""Render joint-v3 ground truth in Colab. No predictions or test scoring."""
import csv
import hashlib
import io
import json
import math
import os
import shutil
import zipfile
from collections import Counter
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

COLORS = ['#3af1c7','#ffbc47','#ff79ac','#86c6ff','#c9a0ff','#f4f065','#ffa492']
BG = '#101e2d'
INK = '#f0f7ff'
SOURCES = ('FMPD','PMID2019','EMDS-7')


@lru_cache(None)
def font(size):
    from matplotlib import get_data_path
    return ImageFont.truetype(str(Path(get_data_path())/'fonts/ttf/DejaVuSans-Bold.ttf'),size)


def choose(rows):
    # Select examples for readability, without consulting model outputs.
    chosen=[]
    for source in SOURCES:
        used=set()
        for target in (3,6):
            def score(r):
                cats={o['category'] for o in r['objects']}
                areas=[(b[2]-b[0])*(b[3]-b[1])/(r['width']*r['height'])
                       for b in [o['box'] for o in r['objects']]]
                return (4*min(2,len(cats)) + 1.2*min(2,len(cats-used))
                        - abs(len(areas)-target) + 6*min(.3,math.sqrt(min(areas)))
                        - 2*('filename_mismatch' in r.get('issues',{})))
            best=max((r for r in rows if r['source']==source and r not in chosen),key=score)
            used.update(o['category'] for o in best['objects'])
            chosen.append(best)
    return chosen


def render(z,r,classes,width,small=False):
    with Image.open(io.BytesIO(z.read(str(r['id'])))) as src:
        pic=src.convert('RGB')
    scale=width/640
    unit=lambda v:max(1,round(v*scale))
    counts=Counter(o['category'] for o in r['objects'])
    ids=sorted(counts)
    title_h=unit(44)
    image_h=unit(406) if small else round(pic.height*width/pic.width)
    ratio=min(width/pic.width,image_h/pic.height)
    w,h=round(pic.width*ratio),round(pic.height*ratio)
    left,top=(width-w)//2,title_h+(image_h-h)//2
    out=Image.new('RGB',(width,title_h+image_h+unit(10+34*math.ceil(len(ids)/2))),BG)
    out.paste(pic.resize((w,h),Image.Resampling.LANCZOS),(left,top))
    d=ImageDraw.Draw(out)
    def text_at(x,y,s,pt,fill=INK,anchor='lm'):
        d.text((x,y),s,font=font(unit(pt)),fill=fill,anchor=anchor)
    text_at(unit(12),title_h//2,f"{r['source']}   /   #{r['id']}",20)
    text_at(width-unit(12),title_h//2,f"{len(r['objects'])} boxes",18,'#adcbdf','rm')
    def badge(x,y,num):
        radius=unit(11)
        d.rounded_rectangle((x-radius,y-radius,x+radius,y+radius),radius=unit(4),
                            fill=COLORS[num%len(COLORS)],outline=BG,width=unit(1))
        text_at(x,y,str(num+1),14,BG,'mm')
    boxes=[]
    for obj in r['objects']:
        x,y,a,b=obj['box']
        assert 0<=x<a<=r['width'] and 0<=y<b<=r['height']
        x,a=[left+round(k*w/r['width']) for k in (x,a)]
        y,b=[top+round(k*h/r['height']) for k in (y,b)]
        num=ids.index(obj['category'])
        boxes.append((x,y,a,b,num))
        d.rectangle((x-1,y-1,a+1,b+1),outline=BG,width=unit(3)+2)
        d.rectangle((x,y,a,b),outline=COLORS[num%len(COLORS)],width=unit(3))
    placed=[]
    for x,y,a,b,num in boxes:
        rad=unit(12)
        def clamp(u,v):
            return (min(width-rad,max(rad,u)),min(image_h+title_h-rad,max(title_h+rad,v)))
        opts=[clamp(u,v) for u,v in [(x+rad,y-rad),(a-rad,y-rad),(x-rad,y+rad),
              (a+rad,y+rad),(x+rad,b+rad),(a-rad,b+rad),(x+rad,y+rad)]]
        def penalty(pt):
            u,v=pt
            return 10*sum(abs(u-p)<2*rad and abs(v-q)<2*rad for p,q in placed)+sum(
                lo-rad<u<hi+rad and up-rad<v<down+rad for lo,up,hi,down,_ in boxes)
        u,v=min(opts,key=penalty)
        placed.append((u,v))
        badge(u,v,num)
    for i,c in enumerate(ids):
        x=unit(24)+width//2*(i%2)
        y=title_h+image_h+unit(22+34*(i//2))
        badge(x,y,i)
        name=classes[c-1].split('/',1)[-1]
        title=f'{name}  ×{counts[c]}'
        size=17
        while font(unit(size)).getlength(title)>width//2-unit(52):
            size-=1
        text_at(x+unit(18),y,title,size)
    return out


def generate(data,archive,meta,out):
    rows=[r for r in meta['images'] if r['split']=='test']
    assert Counter(r['source'] for r in rows)==dict(zip(SOURCES,[57,177,99]))
    assert len({r['id'] for r in rows})==333 and sum(len(r['objects']) for r in rows)==1307
    assert not {r['group'] for r in rows}&{r['group'] for r in meta['images'] if r['split']!='test'}
    with (data/'joint-v3.csv').open(encoding='utf-8-sig') as f:
        test={int(r['id']):r for r in csv.DictReader(f) if r['split']=='test'}
    assert set(test)=={r['id'] for r in rows}
    chosen=choose(rows)
    out.mkdir(parents=True,exist_ok=False)
    for src in SOURCES:
        (out/src).mkdir()
    with zipfile.ZipFile(archive) as z:
        tiles=[render(z,r,meta['classes'],640,True) for r in chosen]
        heights=[max(a.height,b.height) for a,b in zip(tiles[::2],tiles[1::2])]
        sheet=Image.new('RGB',(1316,sum(heights)+48),'#e6eff4')
        y=12
        for i,h in enumerate(heights):
            for j in range(2):
                sheet.paste(tiles[i*2+j],(12+652*j,y))
            y+=h+12
        sheet.save(out/'00-Test-Ground-Truth.jpg',quality=88,optimize=True)
        with (out/'01-Test-Boxes.csv').open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f)
            w.writerow(['source','image_id','file_name','width','height','annotation_id',
                        'class_id','class_name','xmin','ymin','xmax','ymax','unknown_in_image','image_flags'])
            for r in rows:
                assert [o['category'] for o in r['objects']]==list(map(int,test[r['id']]['category_ids'].split()))
                name=out/r['source']/f"{r['source']}-{r['id']}.jpg"
                render(z,r,meta['classes'],1152).save(name,quality=90)
                for o in r['objects']:
                    w.writerow([r['source'],r['id'],r['file_name'],r['width'],r['height'],o['id'],
                                o['category'],meta['classes'][o['category']-1],*o['box'],
                                r.get('unknown_raw',''),json.dumps(r.get('issues',{}))])
    return [(r['id'],len(r['objects'])) for r in chosen]
