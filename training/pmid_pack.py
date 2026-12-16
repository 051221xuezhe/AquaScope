"""PMID2019 train-only extension. Keep official IDs and labels, no image transfer to browser."""
import csv
import hashlib
import io
import json
import re
import shutil
import time
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from PIL import Image, ImageOps
from fmpd import digest

PACK = 'pmid1770-v1.zip'


def stage_marine(drive,work):
    """Validate the train-only extension before adding any of its images to a run."""
    report=json.loads((drive/'pmid1770.json').read_text(encoding='utf-8'))
    pack=work/PACK
    if not pack.exists() or digest(pack)!=report['sha256']:
        shutil.copyfile(drive/PACK,pack)
        if digest(pack)!=report['sha256']:
            raise IOError('PMID checksum mismatch')
    with zipfile.ZipFile(pack) as z:
        data=json.loads(z.read('marine.json'))
        classes,images=data['classes'],data['images']
        if classes!=report['classes'] or classes!=sorted(set(classes)) or len(images)!=1770:
            raise ValueError('Wrong PMID extension')
        names=set()
        counts=Counter()
        for im in images:
            if im['source']!='PMID2019' or im['split']!='train' or int(im['id'])<100000:
                raise ValueError('Unexpected PMID image or split')
            names.add(f"images/{int(im['id'])}.jpg")
            for obj in im['objects']:
                c=obj['category']-6
                if not 0<=c<len(classes) or classes[c]!=obj['label'] or int(obj['id'])<=1000000:
                    raise ValueError('Bad PMID object')
                counts[obj['label']]+=1
                names.add(f"crops/{int(obj['id'])}.png")
        if counts!=report['counts'] or sum(counts.values())!=3906 or len(names)!=5676:
            raise ValueError('PMID count or ID mismatch')
        for name in sorted(names):
            z.extract(name,work)
    return images,classes,report['sha256']


def read_voc(xml, filename):
    if len(xml)>4_000_000 or b'<!' in xml.replace(b'\0',b''):
        raise ValueError('unexpected XML')
    root = ET.fromstring(xml)
    for e in root.iter():
        e.tag = e.tag.lower()
    if root.findtext('filename','').strip().replace('\\','/').split('/')[-1] != filename:
        raise ValueError('filename mismatch')
    w,h = [int(root.findtext('size/'+k)) for k in ('width','height')]
    objects = []
    for obj in root.findall('object'):
        if obj.findtext('difficult','0').strip().casefold() in ('1','yes','true'):
            continue
        label = ' '.join(obj.findtext('name','').casefold().split())
        x,y,r,b = [int(obj.findtext('bndbox/'+k)) for k in ('xmin','ymin','xmax','ymax')]
        if not label or not (0<=x<r<=w and 0<=y<b<=h) or obj.findtext('truncated','0').strip()=='1':
            raise ValueError('unexpected box')
        # VOC uses inclusive endpoints, generally starting at 1. Retain raw XML too.
        objects.append({'label':label,'box':[max(x-1,0),max(y-1,0),r,b]})
    return w,h,objects


def cache_inputs(project, tmp):
    candidates=project/'PMID2019-audit/priority_multiclass.csv'
    with candidates.open(encoding='utf-8-sig',newline='') as f:
        rows=list(csv.DictReader(f))
    names=[r['filename'] for r in rows]
    if (len(names)!=1770 or len(set(names))!=1770 or
            any(not re.fullmatch(r'[0-9]+\.(?:jpg|jpeg)',n,re.I) for n in names)):
        raise ValueError('Unexpected candidates')
    tmp.mkdir(parents=True,exist_ok=True)
    print('Candidates:',len(names),'Source folders:',
          [d.name for d in project.iterdir() if d.is_dir()],flush=True)
    def fetch(name):
        for folder,fn in [('Annotations',Path(name).stem+'.xml'),('JPEGImages',name)]:
            target=tmp/fn
            if target.exists() and target.stat().st_size:
                continue
            part=tmp/(fn+'.part')
            shutil.copyfile(project/folder/fn,part)
            part.replace(target)
    pending=names
    for attempt in range(3):
        errors={}
        with ThreadPoolExecutor(12 if attempt==0 else 4) as pool:
            futures={pool.submit(fetch,n):n for n in pending}
            for i,future in enumerate(as_completed(futures),1):
                try:
                    future.result()
                except OSError as exc:
                    errors[futures[future]]=str(exc)
                if i%250==0 or i==len(futures):
                    print('Cached',len(names)-len(pending)+i-len(errors),'errors',len(errors),flush=True)
                if i==15 and len(errors)==15:
                    print('Check source',list(errors.items())[:1],flush=True)
        if not errors:
            return rows
        print(list(errors.items())[:3],flush=True)
        pending=list(errors)
        time.sleep(5)
    raise IOError(f'{len(errors)} pairs unavailable')


def source_splits(project):
    lookup={}
    for split in ('train','val','test'):
        for key in (project/'ImageSets/Main'/f'{split}.txt').read_text(encoding='utf-8-sig').split():
            if key in lookup:
                raise ValueError(f'Repeated ID: {key}')
            lookup[key]=split
    return lookup


def build(project,tmp,rows):
    splits=source_splits(project)
    images,labels=[],Counter()
    for row in rows:
        filename=row['filename']
        key=Path(filename).stem
        w,h,objects=read_voc((tmp/f'{key}.xml').read_bytes(),filename)
        counts=Counter(o['label'] for o in objects)
        expected=Counter({v.rsplit(' x',1)[0]:int(v.rsplit(' x',1)[1]) for v in row['labels'].split(' | ')})
        if counts!=expected or len(counts)<2 or len(objects)!=int(row['objects']):
            raise ValueError('Annotation mismatch '+filename)
        labels.update(counts)
        images.append(dict(id=100000+int(key),source='PMID2019',source_id=key,source_split=splits[key],
                           split='train',file_name=filename,width=w,height=h,objects=objects))
    if sum(labels.values())!=3906 or len(images)!=1770:
        raise ValueError('Wrong sample count')
    classes=sorted(labels)
    pixels=Counter()
    aid=1000000
    with zipfile.ZipFile(tmp/PACK,'w',zipfile.ZIP_STORED) as out:
        for i,im in enumerate(images,1):
            raw=(tmp/im['file_name']).read_bytes()
            with Image.open(io.BytesIO(raw)) as src:
                if src.size!=(im['width'],im['height']):
                    raise ValueError(('Size mismatch',im['file_name'],src.size))
                image=src.convert('RGB')
            im['pixels_sha256']=hashlib.sha256(image.tobytes()).hexdigest()
            pixels[im['pixels_sha256']]+=1
            out.writestr(f"images/{im['id']}.jpg",raw)
            out.writestr(f"xml/{im['source_id']}.xml",(tmp/(im['source_id']+'.xml')).read_bytes())
            for obj in im['objects']:
                aid+=1
                obj.update(id=aid,category=6+classes.index(obj['label']))
                crop=ImageOps.pad(image.crop(obj['box']),(224,224),method=Image.Resampling.BILINEAR,
                                  color=(124,116,104))
                buffer=io.BytesIO()
                crop.save(buffer,'PNG',compress_level=1)
                out.writestr(f'crops/{aid}.png',buffer.getvalue())
            if i%300==0:
                print('Decoded and packed',i,flush=True)
        out.writestr('marine.json',json.dumps(dict(classes=classes,images=images)),zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(tmp/PACK) as archive:
        if archive.testzip() or len(archive.namelist())!=2*1770+3906+1:
            raise IOError('Pack verification failed')
    report=dict(sha256=digest(tmp/PACK),bytes=(tmp/PACK).stat().st_size,classes=classes,
                boxes=sum(labels.values()),train=len(images),duplicate_pixels=len(images)-len(pixels),
                counts=labels,source_splits=Counter(im['source_split'] for im in images))
    dest=project/'data'
    partial=dest/(PACK+'.part')
    shutil.copyfile(tmp/PACK,partial)
    if digest(partial)!=report['sha256']:
        raise IOError('Copy failed verification')
    partial.replace(dest/PACK)
    with (dest/'pmid1770.csv').open('w',encoding='utf-8-sig',newline='') as stream:
        fields=['id','file_name','source_split','split','pixels_sha256','boxes']
        writer=csv.DictWriter(stream,fields)
        writer.writeheader()
        for im in images:
            writer.writerow({**{k:im[k] for k in fields[:-1]},'boxes':len(im['objects'])})
    (dest/'pmid1770.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print('Verified PMID pack:',json.dumps(report,ensure_ascii=False))
    return report
