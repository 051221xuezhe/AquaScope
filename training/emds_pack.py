"""Build and verify the EMDS-7 train-only extension inside Colab."""
import csv
import hashlib
import io
import json
import shutil
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from pathlib import Path

from PIL import Image, ImageOps

PACK = 'emds990-v1.zip'
REPORT = 'emds990-v1.json'


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def read_csv(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


def select(audit):
    candidates = read_csv(audit/'review_multibox.csv')
    priority = read_csv(audit/'priority_multiclass.csv')
    all_names = {r['file'] for r in candidates}
    excluded = {r['file'] for r in priority}
    if (len(candidates), len(all_names), len(priority), len(excluded)) != (1052,1052,62,62):
        raise ValueError('Wrong EMDS-7 audit lists')
    if not excluded <= all_names:
        raise ValueError('Priority list is not a subset')
    rows = [r for r in candidates if r['file'] not in excluded]
    if (len(rows), sum(int(r['unknown_raw'])>0 for r in rows),
            sum(int(r['candidates']) for r in rows)) != (990,877,3458):
        raise ValueError('Unexpected EMDS-7 selection')
    return rows


def objects_for(xml, row):
    from emds_audit import ALGAE, inspect_xml
    size = int(row['width']), int(row['height'])
    meta = inspect_xml(xml, row['file'], size)
    if meta['labels'] != json.loads(row['labels']) or meta['issues'] != json.loads(row['issues']):
        raise ValueError('EMDS-7 annotation changed')
    root = ET.fromstring(xml)
    for elem in root.iter():
        elem.tag = elem.tag.lower()
    objects = []
    for obj in root.findall('object'):
        label = obj.findtext('name','').strip().upper()
        if label not in ALGAE or obj.findtext('difficult','0').strip().lower() in ('1','true','yes'):
            continue
        x,y,r,b = [int(obj.findtext('bndbox/'+k)) for k in ('xmin','ymin','xmax','ymax')]
        if not (0 <= x < r <= size[0] and 0 <= y < b <= size[1]):
            raise ValueError('Invalid EMDS-7 box')
        objects.append(dict(label=label, box=[max(0,x-1),max(0,y-1),r,b],
                            truncated=obj.findtext('truncated','0').strip()=='1'))
    if len(objects) != int(row['candidates']) or len(objects)<2:
        raise ValueError('EMDS-7 count mismatch')
    return objects


def build(project, archive, tmp):
    from emds_audit import inventory
    data = project/'data'
    rows = select(project/'EMDS7-audit')
    offset = 5 + len(json.loads((data/'pmid1770.json').read_text())['classes'])
    tmp.mkdir(exist_ok=True, parents=True)
    images = []
    counts = Counter()
    with zipfile.ZipFile(archive) as src, zipfile.ZipFile(tmp/PACK,'w') as out:
        photos, annotations = inventory(src,'.png'), inventory(src,'.xml')
        aid = 2000000
        for i,row in enumerate(rows,1):
            key = Path(row['file']).stem.casefold()
            xml = src.read(annotations[key])
            objects = objects_for(xml,row)
            raw = src.read(photos[key])
            with Image.open(io.BytesIO(raw)) as img:
                rgb = img.convert('RGB')
            if rgb.size != (int(row['width']),int(row['height'])) or hashlib.sha256(rgb.tobytes()).hexdigest()!=row['pixels_sha256']:
                raise ValueError('Image differs from audit')
            iid = 200000+i
            out.writestr(f'images/{iid}.png', raw)
            out.writestr(f'xml/{iid}.xml', xml, zipfile.ZIP_DEFLATED)
            images.append(dict(source='EMDS-7', split='train', source_split='',
                               id=iid, file_name=row['file'], width=rgb.width, height=rgb.height,
                               pixels_sha256=row['pixels_sha256'], unknown_raw=int(row['unknown_raw']),
                               issues=json.loads(row['issues']), objects=objects))
            for obj in objects:
                aid += 1
                obj['id'] = aid
                counts[obj['label']] += 1
                crop = ImageOps.pad(rgb.crop(obj['box']), (224,224),
                                    method=Image.Resampling.BILINEAR,color=(124,116,104))
                buf = io.BytesIO()
                crop.save(buf,'PNG',compress_level=1)
                out.writestr(f'crops/{aid}.png',buf.getvalue())
            if i%200==0:
                print('EMDS packed',i,flush=True)
        classes = sorted(counts)
        for im in images:
            for o in im['objects']:
                o['category'] = offset+1+classes.index(o['label'])
        out.writestr('emds.json',json.dumps(dict(images=images, classes=classes)),zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(tmp/PACK) as z:
        if len(z.namelist())!=5439 or z.testzip():
            raise IOError('EMDS archive CRC or entry count failed')
    report = dict(sha256=sha(tmp/PACK), bytes=(tmp/PACK).stat().st_size, train=len(images),
                  boxes=sum(counts.values()), classes=classes, counts=counts, offset=offset,
                  selection='review_multibox.csv minus priority_multiclass.csv',
                  unknown_images=sum(bool(im['unknown_raw']) for im in images),
                  unknown_boxes=sum(im['unknown_raw'] for im in images),
                  filename_mismatch=sum('filename_mismatch' in im['issues'] for im in images),
                  truncated_images=sum('truncated' in im['issues'] for im in images),
                  duplicate_pixels=len(images)-len({im['pixels_sha256'] for im in images}))
    (tmp/REPORT).write_text(json.dumps(report,indent=2),encoding='utf8')
    return report


def stage_emds(data, work, offset):
    report = json.loads((data/REPORT).read_text(encoding='utf8'))
    work.mkdir(parents=True, exist_ok=True)
    path = work/PACK
    if not path.exists() or sha(path)!=report['sha256']:
        shutil.copyfile(data/PACK,path)
        if sha(path)!=report['sha256']:
            raise IOError('EMDS checksum mismatch')
    with zipfile.ZipFile(path) as z:
        index = json.loads(z.read('emds.json'))
        images, classes = index['images'], index['classes']
        if (classes!=report['classes'] or classes!=sorted(set(classes)) or
                offset!=report['offset'] or len(images)!=990):
            raise ValueError('Wrong EMDS index')
        counts = Counter()
        names = set()
        for i,im in enumerate(images,1):
            if (im['source']!='EMDS-7' or im['split']!='train' or
                    im['id']!=200000+i or len(im['objects'])<2):
                raise ValueError('Wrong EMDS image or split')
            names.add(f"images/{int(im['id'])}.png")
            for o in im['objects']:
                c = o['category']-offset-1
                if not 0<=c<len(classes) or classes[c]!=o['label'] or not 2000000<int(o['id'])<=2003458:
                    raise ValueError('Wrong EMDS object')
                counts[o['label']] += 1
                names.add(f"crops/{int(o['id'])}.png")
        if counts!=report['counts'] or sum(counts.values())!=3458 or len(names)!=4448:
            raise ValueError('Wrong EMDS counts or IDs')
        for name in sorted(names):
            z.extract(name,work)
    return images,classes,report['sha256']


def publish(project,tmp):
    data = project/'data'
    old = read_csv(data/'joint-v1.csv')
    report = json.loads((tmp/REPORT).read_text())
    offset = 5+len(json.loads((data/'pmid1770.json').read_text())['classes'])
    images,classes,_ = stage_emds(tmp,tmp,offset)
    expected = select(project/'EMDS7-audit')
    if [i['file_name'] for i in images]!=[r['file'] for r in expected]:
        raise ValueError('Selection differs from saved audit')
    for im in images:
        with Image.open(tmp/f"images/{im['id']}.png") as img:
            if img.size!=(im['width'],im['height']):
                raise ValueError('Bad staged image')
        for o in im['objects']:
            with Image.open(tmp/f"crops/{o['id']}.png") as crop:
                if crop.size!=(224,224):
                    raise ValueError('Bad staged crop')
    joint = old+[dict(source='EMDS-7',id=str(im['id']),file_name=im['file_name'],split='train',
                      source_split='',boxes=str(len(im['objects'])),
                      category_ids=' '.join(str(o['category']) for o in im['objects'])) for im in images]
    splits = Counter(r['split'] for r in joint)
    boxes = sum(int(r['boxes']) for r in joint if r['split']=='train')
    if (splits!={'train':2931,'val':57,'test':57,'negative_check':8} or boxes!=9172 or
            len({int(r['id']) for r in joint})!=len(joint)):
        raise ValueError('Joint integrity check failed')
    index = 'joint-v2.csv'
    with (tmp/index).open('w',encoding='utf-8-sig',newline='') as f:
        writer = csv.DictWriter(f,fieldnames=list(old[0]))
        writer.writeheader()
        writer.writerows(joint)
    for name in (PACK,REPORT,index):
        target = data/name
        expected_hash = report['sha256'] if name==PACK else sha(tmp/name)
        if target.exists():
            if sha(target)!=expected_hash:
                raise FileExistsError(name)
            continue
        partial = data/(name+'.part')
        shutil.copyfile(tmp/name,partial)
        if sha(partial)!=expected_hash:
            raise IOError('Drive checksum mismatch')
        partial.replace(target)
    if read_csv(data/index)!=joint:
        raise IOError('Drive index verification failed')
    return dict(splits=splits,train_boxes=boxes,classes=offset+len(classes),sha256=report['sha256'])
