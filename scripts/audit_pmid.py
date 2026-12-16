"""Audit only Pascal VOC XML. No image access, model or training dependencies."""
import csv
import hashlib
import json
import re
import statistics
import xml.etree.ElementTree as ET
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

MAX_BYTES = 4_000_000


def parse_xml(data, name):
    if len(data) > MAX_BYTES or re.search(br'<!\s*(ENTITY|DOCTYPE)', data.replace(b'\0', b''), re.I):
        raise ValueError('unsafe_xml')
    root = ET.fromstring(data)
    for e in root.iter():
        e.tag = e.tag.lower()
    if root.tag != 'annotation':
        raise ValueError('not_voc')
    filename = root.findtext('filename', '').strip().replace('\\','/').split('/')[-1]
    w, h = [int(root.findtext('size/'+key, '0')) for key in ('width','height')]
    if min(w,h) < 1:
        raise ValueError('dimensions')
    issues = Counter()
    objs = root.findall('object')
    if Path(filename).stem.casefold() != Path(name).stem.casefold():
        issues['file_mismatch'] += 1
    if root.find('object_num') is not None and root.findtext('object_num','').strip() != str(len(objs)):
        issues['count_mismatch'] += 1
    boxes = {}
    for obj in objs:
        label = ' '.join(obj.findtext('name','').casefold().split())
        if not label:
            issues['missing_label'] += 1
            continue
        try:
            box = tuple(int(obj.findtext('bndbox/'+k,'')) for k in ('xmin','ymin','xmax','ymax'))
        except ValueError:
            issues['bad_coord'] += 1
            continue
        x,y,r,b = box
        if not (0 <= x < r <= w and 0 <= y < b <= h):
            issues['invalid_box'] += 1
            continue
        if obj.findtext('difficult','0').strip().casefold() in ('1','true','yes'):
            issues['difficult'] += 1
            continue
        if obj.findtext('truncated','0').strip() == '1':
            issues['truncated'] += 1
        if box in boxes:
            issues['duplicate' if label == boxes[box] else 'conflict'] += 1
            continue
        boxes[box] = label
    small = [v for (x,y,r,b),v in boxes.items() if 100*(r-x+1)*(b-y+1) < w*h]
    return dict(xml=name, filename=filename, width=w, height=h, raw=len(objs), n=len(boxes),
                small=len(small), classes=len(set(boxes.values())), small_classes=len(set(small)),
                labels=Counter(boxes.values()), issues=issues,
                geometry=hashlib.sha256(repr((w,h,sorted(boxes.items()))).encode()).hexdigest())


def read_one(path):
    with path.open('rb') as f:
        return parse_xml(f.read(MAX_BYTES+1), path.name)


def collect(source, cache, workers=10):
    paths = sorted(p for p in Path(source).iterdir() if p.suffix.lower()=='.xml')
    print('XML files listed:',len(paths),flush=True)
    if not paths:
        raise ValueError('No XML')
    known = {}
    if cache.exists():
        for line in cache.read_text(encoding='utf-8').splitlines():
            if line:
                row = json.loads(line)
                known[row['xml']] = row
    pending = [p for p in paths if p.name not in known]
    errors = {}
    with cache.open('a',encoding='utf-8') as out:
        for attempt in range(3):
            if not pending:
                break
            with ThreadPoolExecutor(workers if not attempt else 4) as pool:
                futures = {pool.submit(read_one,p):p for p in pending}
                pending = []
                for task in as_completed(futures):
                    p = futures[task]
                    try:
                        row = task.result()
                    except (OSError, ET.ParseError, ValueError, LookupError) as e:
                        errors[p.name] = str(e)
                        pending.append(p)
                        continue
                    errors.pop(p.name,None)
                    known[p.name] = row
                    out.write(json.dumps(row,ensure_ascii=False)+'\n')
                    if len(known)%500==0:
                        out.flush()
                        print('XML parsed:',len(known),flush=True)
            print('Parsed:',len(known),'errors:',len(errors),list(errors.items())[:3],flush=True)
    return [known[p.name] for p in paths if p.name in known], errors


def summarize(rows):
    counts = [r['n'] for r in rows]
    labels, problems = Counter(),Counter()
    filenames = Counter(r['filename'].casefold() for r in rows)
    for r in rows:
        labels.update(r['labels'])
        problems.update(r['issues'])
    return dict(images=len(rows),unique_filenames=len(filenames),raw=sum(r['raw'] for r in rows),
                valid=sum(counts),small=sum(r['small'] for r in rows),
                median=statistics.median(counts) if counts else None,max=max(counts,default=0),
                at_least={i:sum(n>=i for n in counts) for i in (1,2,3,5,10,20)},
                multi_class=sum(r['classes']>=2 for r in rows),
                two_small=sum(r['small']>=2 for r in rows),
                two_small_multi=sum(r['small']>=2 and r['classes']>=2 for r in rows),
                two_small_classes=sum(r['small_classes']>=2 for r in rows),
                issues=problems,labels=dict(labels.most_common()),
                duplicates=sum(n-1 for n in Counter(r['geometry'] for r in rows if r['n']).values()),
                sizes=Counter(f"{r['width']}x{r['height']}" for r in rows).most_common(8),
                densest=[(r['xml'],r['n'],r['classes'],r['small']) for r in
                         sorted(rows,key=lambda r:-r['n'])[:5]])


def export(rows,errors,folder):
    folder.mkdir(parents=True,exist_ok=True)
    summary = summarize(rows)
    summary['errors'] = errors
    print(json.dumps(summary,ensure_ascii=False)[:3600])
    (folder/'summary.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False),encoding='utf-8')
    if not rows:
        return
    geometries = Counter(r['geometry'] for r in rows)
    review = [dict(filename=r['filename'],objects=r['n'],classes=r['classes'],small=r['small'],
                   small_classes=r['small_classes'],truncated=r['issues'].get('truncated',0),
                   invalid=r['issues'].get('invalid_box',0),same_geometry=geometries[r['geometry']],
                   labels=' | '.join(f'{k} x{v}' for k,v in sorted(r['labels'].items())))
              for r in rows if r['n'] >= 2]
    review.sort(key=lambda r:(r['invalid']>0,r['same_geometry']>1,r['truncated']>0,
                              -r['classes'],-r['objects'],-r['small'],r['filename']))
    priority = [r for r in review if r['classes']>=2 and not r['truncated']
                and not r['invalid'] and r['same_geometry']==1]
    if review:
        for title,items in [('review_multibox',review),('priority_multiclass',priority)]:
            with (folder/(title+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
                writer=csv.DictWriter(f,fieldnames=list(review[0]))
                writer.writeheader()
                writer.writerows(items)
    for name, subset in [('fields',rows),('multi',[r for r in rows if r['n']>=2]),
                         ('small',[r for r in rows if r['small']>=2])]:
        with (folder/(name+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=list(rows[0]))
            writer.writeheader()
            for r in subset:
                writer.writerow({**r,'labels':json.dumps(r['labels'],ensure_ascii=False),
                                 'issues':json.dumps(r['issues'])})
    print('Saved:',folder,flush=True)
