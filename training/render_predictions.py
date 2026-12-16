"""Plot detector output on the six compressed Colab previews, without reading annotations."""
import hashlib
import json
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


EXAMPLES = (134,290,107014,100799,200754,200811)
BASE=Path(__file__).resolve().parents[1]
CACHE=BASE/'.cache/joint-03-preview'
DEST=BASE/'experiments/joint-03-preview'
INK='#0d2234'
GREEN='#20ffb4'


@lru_cache(None)
def font(size):
    return ImageFont.truetype('msyhbd.ttc',size)


def overlay(im,r,width,small=False):
    h=round(im.height*width/im.width)
    header=48 if small else 62
    canvas=Image.new('RGB',(width,h+header),INK)
    canvas.paste(im.resize((width,h),Image.Resampling.LANCZOS),(0,header))
    draw=ImageDraw.Draw(canvas)
    title=font(21 if small else 26)
    draw.text((16,header//2),f"{r['source']}    #{r['id']}",font=title,fill='white',anchor='lm')
    draw.text((width-16,header//2),f"{len(r['boxes'])} 个预测框",font=title,fill=GREEN,anchor='rm')
    marks=[]
    for obj in r['boxes']:
        x,y,a,b=obj['xyxy']
        assert 0<=x<a<=im.width and 0<=y<b<=im.height and obj['score']>=r['threshold']
        x,a=[round(u*(width-1)/im.width) for u in (x,a)]
        y,b=[header+round(u*(h-1)/im.height) for u in (y,b)]
        label=f"{100*obj['score']:.1f}%"
        if obj['label']=='non-target':
            label='干扰 '+label
        marks.append(((x,y,a,b),label,GREEN if obj['label']=='target' else '#ffb650'))
    line=3 if small else 4
    for (x,y,a,b),label,color in marks:
        draw.rectangle((x-1,y-1,a+1,b+1),outline=INK,width=line+2)
        draw.rectangle((x,y,a,b),outline=color,width=line)
    used=[]
    f=font(17 if small else 22)
    def overlap(t,q):
        return max(0,min(t[2],q[2])-max(t[0],q[0]))*max(0,min(t[3],q[3])-max(t[1],q[1]))
    for (x,y,a,b),label,color in marks:
        w=round(f.getlength(label))+16
        ht=f.size+10
        options=[]
        for px,py in [(x,y-ht),(a-w,y-ht),(x,b),(a-w,b),(a,y),(x-w,y),(x,y),(a-w,b-ht)]:
            px=max(1,min(px,width-w-2))
            py=max(header,min(py,h+header-ht-1))
            options.append((px,py,px+w,py+ht))
        def cost(t):
            return (sum(overlap(t,q) for q in used)*100+
                    sum(overlap(t,m[0]) for m in marks))
        rect=min(options,key=cost)
        used.append(rect)
        draw.rounded_rectangle(rect,radius=4,fill=color,outline=INK,width=1)
        draw.text((rect[0]+w/2,rect[1]+ht/2-1),label,font=f,fill=INK,anchor='mm')
    return canvas


def render():
    DEST.mkdir(exist_ok=True,parents=True)
    records,tiles=[],[]
    for iid in EXAMPLES:
        r=json.loads((CACHE/f'{iid}.json').read_text())
        photo=CACHE/f'{iid}.jpg'
        assert r['id']==iid and hashlib.sha256(photo.read_bytes()).hexdigest()==r['sha']
        with Image.open(photo) as im:
            assert im.size==(r['width'],r['height'])
            overlay(im,r,im.width).save(DEST/f'{iid}.jpg',quality=94,subsampling=0)
            tiles.append(overlay(im,r,622,True))
        records.append(r)
    (DEST/'predictions.json').write_text(json.dumps(records,indent=2),encoding='utf8')
    heights=[max(a.height,b.height) for a,b in zip(tiles[::2],tiles[1::2])]
    out=Image.new('RGB',(1292,94+sum(heights)+48),'#edf3f6')
    d=ImageDraw.Draw(out)
    d.text((16,44),'测试集  ·  模型预测框',font=font(33),fill=INK,anchor='lm')
    d.text((1276,46),'Faster R-CNN   /   置信度 ≥ 0.50   /   未叠加真值',font=font(21),fill='#395566',anchor='rm')
    y=94
    for i,h in enumerate(heights):
        for j in range(2):
            tile=tiles[2*i+j]
            out.paste(tile,(16+j*638,y))
        y+=h+16
    out.save(DEST/'predictions.jpg',quality=92,subsampling=0,optimize=True)


if __name__=='__main__':
    render()
