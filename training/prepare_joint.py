"""Colab CPU preparation. Keep v2 archives and existing FMPD folds intact."""
import csv
import hashlib
import io
import json
import random
import shutil
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

SOURCES = [('FMPD','fmpd-v1.zip','summary.json','index.json','tif'),
           ('PMID2019','pmid1770-v1.zip','pmid1770.json','marine.json','jpg'),
           ('EMDS-7','emds990-v1.zip','emds990-v1.json','emds.json','png')]
SPLITS = ['train','val','test','negative_check']


def sha(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def cache(project, tmp, hashes=None):
    rows, labels, thumbs = [], [], []
    data = project/'data'
    tmp.mkdir(exist_ok=True, parents=True)
    with (data/'joint-v2.csv').open(encoding='utf-8-sig') as f:
        v2 = {int(r['id']):r for r in csv.DictReader(f)}
    with zipfile.ZipFile(tmp/'frames.zip','w') as frames, (tmp/'crops.bin').open('wb') as crops:
        for i,(source,pack,manifest,key,ext) in enumerate(SOURCES):
            expected = json.loads((data/manifest).read_text())['sha256']
            path = tmp/pack
            if not path.exists():
                shutil.copyfile(data/pack,path)
            if (hashes[i] if hashes else sha(path))!=expected:
                raise ValueError('Source hash mismatch '+pack)
            with zipfile.ZipFile(path) as z:
                index = json.loads(z.read(key))
                low = len(labels)
                labels.extend([source+'/'+c for c in index['classes']])
                for im in index['images']:
                    iid = im['id']
                    ref = v2.pop(iid)
                    cats = [o['category'] for o in im['objects']]
                    if (ref['file_name']!=im['file_name'] or ref['split']!=im['split'] or
                            cats!=list(map(int,ref['category_ids'].split())) or
                            not all(low<c<=len(labels) for c in cats)):
                        raise ValueError('Invalid v2 metadata')
                    im.update(source=source, v2_split=im['split'])
                    with Image.open(io.BytesIO(z.read(f'images/{iid}.{ext}'))) as original:
                        img = original.convert('RGB')
                    digest = hashlib.sha256(img.tobytes()).hexdigest()
                    if digest!=im.get('pixels_sha256',digest) or img.size!=(im['width'],im['height']):
                        raise ValueError('Image integrity failure')
                    im['pixels_sha256'] = digest
                    thumb = img.convert('L').resize((32,32),Image.Resampling.BILINEAR)
                    thumbs.append(np.asarray(thumb,dtype=np.float32).reshape(-1))
                    img.thumbnail((1024,1024),Image.Resampling.LANCZOS)
                    buf = io.BytesIO()
                    img.save(buf,'JPEG',quality=94,subsampling=0)
                    frames.writestr(str(iid),buf.getvalue())
                    for o in im['objects']:
                        with Image.open(io.BytesIO(z.read(f"crops/{o['id']}.png"))) as crop:
                            crop = crop.convert('RGB').resize((160,160),Image.Resampling.BILINEAR)
                            crops.write(crop.tobytes())
                    rows.append(im)
                    if len(rows)%250==0:
                        print('Cached',len(rows),flush=True)
    if v2 or len(rows)!=3053 or len(labels)!=61 or sum(len(r['objects']) for r in rows)!=10526:
        raise ValueError('Incomplete dataset')
    print('Cache complete',len(rows),flush=True)
    return rows, labels, np.stack(thumbs)


def groups(rows, thumbs, frames):
    parent = list(range(len(rows)))
    def find(i):
        while parent[i]!=i:
            parent[i]=parent[parent[i]]
            i=parent[i]
        return i
    seen = {}
    for i,r in enumerate(rows):
        parent[i] = seen.setdefault(r['pixels_sha256'],i)
    # Conservative screen for re-encoded versions at the same position and scale.
    features = thumbs - thumbs.mean(axis=1,keepdims=True)
    features /= np.maximum(np.linalg.norm(features,axis=1,keepdims=True),1e-6)
    similarity = features @ features.T
    details = {}
    def detail(i):
        if i not in details:
            with Image.open(io.BytesIO(z.read(str(rows[i]['id'])))) as im:
                a=im.convert('L').resize((512,512),Image.Resampling.BILINEAR).crop((48,48,464,464))
            f=np.asarray(a,dtype='float32')-np.asarray(a.filter(ImageFilter.GaussianBlur(5)),dtype='float32')
            details[i]=(f/max(1e-6,np.linalg.norm(f))).ravel()
        return details[i]
    with zipfile.ZipFile(frames) as z:
        for i,j in zip(*np.where(np.triu(similarity>=.995,1))):
            if np.abs(thumbs[i]-thumbs[j]).mean()<=3 and detail(i) @ detail(j)>=.60:
                parent[find(int(j))]=find(int(i))
    for i,r in enumerate(rows):
        r['group'] = rows[find(i)]['id']


def stratify(rows, seed=20261215):
    rng = random.Random(seed)
    grouped = defaultdict(list)
    for im in rows:
        grouped[im['group']].append(im)
    for members in grouped.values():
        fixed = {r['split'] for r in members if r['source']=='FMPD'}
        if len(fixed)>1:
            raise ValueError('Possible leak between fixed FMPD folds')
        for im in members:
            im['split'] = next(iter(fixed),'train')
    for source in ('PMID2019','EMDS-7'):
        subset = [r for r in rows if r['source']==source]
        if not subset:
            continue
        # Keep duplicate groups out of evaluation, sample single views only.
        available = [r for r in subset if len(grouped[r['group']])==1]
        rng.shuffle(available)
        cats = {r['id']:set(o['category'] for o in r['objects']) for r in subset}
        totals = Counter(c for r in subset for c in cats[r['id']])
        remain = Counter(c for r in subset if r['split']=='train' for c in cats[r['id']])
        held = {s:Counter(c for r in subset if r['split']==s for c in cats[r['id']]) for s in ('val','test')}
        need = {s:round(len(subset)*.1)-sum(r['split']==s for r in subset) for s in held}
        while max(need.values())>0:
            for s in held:
                if need[s]<=0:
                    continue
                gains = {c:(1-held[s][c]/max(1,n*.1)) + (10 if n>=3 and not held[s][c] else 0)
                         for c,n in totals.items()}
                def score(r):
                    labels = cats[r['id']]
                    if any(remain[c]<=1 for c in labels):
                        return -float('inf')
                    return sum(gains[c] for c in labels)/len(labels)
                choice = max(available,key=score)
                if not np.isfinite(score(choice)):
                    raise ValueError('Insufficient independent groups')
                choice['split']=s
                available.remove(choice)
                held[s].update(cats[choice['id']])
                remain.subtract(cats[choice['id']])
                need[s]-=1
    if any(len({r['split'] for r in g})!=1 for g in grouped.values()):
        raise AssertionError('Leaking group')


def publish(project,tmp,rows,labels,thumbs):
    groups(rows,thumbs,tmp/'frames.zip')
    stratify(rows)
    stats = {}
    for s in SPLITS:
        subset = [r for r in rows if r['split']==s]
        counts = Counter(o['category'] for r in subset for o in r['objects'])
        stats[s] = dict(images=len(subset), boxes=sum(counts.values()), classes=len(counts),
                        sources=Counter(r['source'] for r in subset), counts=counts)
    if [v['images'] for v in stats.values()]!=[2379,333,333,8] or stats['train']['classes']!=61:
        raise ValueError(str([(k,v['images'],v['classes']) for k,v in stats.items()]))
    if (tmp/'crops.bin').stat().st_size!=10526*160*160*3:
        raise IOError('Incomplete cache')
    with (tmp/'joint-v3.csv').open('w',encoding='utf-8-sig',newline='') as f:
        cols = ['source','id','file_name','v2_split','split','group','pixels_sha256','boxes','category_ids']
        w=csv.DictWriter(f,fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow({**{k:r[k] for k in cols[:-2]},'boxes':len(r['objects']),
                        'category_ids':' '.join(str(o['category']) for o in r['objects'])})
    files = ['crops.bin','frames.zip','joint-v3.csv']
    hashes = {name:sha(tmp/name) for name in files}
    metadata = dict(images=rows,classes=labels,stats=stats,sha256=hashes,seed=20261215)
    (tmp/'joint-v3.json').write_text(json.dumps(metadata),encoding='utf8')
    dest = project/'data'/'joint-v3'
    dest.mkdir(exist_ok=True)
    for name in files+['joint-v3.json']:
        target=dest/name
        expected=hashes[name] if name in hashes else sha(tmp/name)
        if target.exists():
            if sha(target)!=expected:
                raise FileExistsError(name)
            continue
        part=dest/(name+'.part')
        shutil.copyfile(tmp/name,part)
        if sha(part)!=expected:
            raise IOError(name)
        part.replace(target)
    return stats
