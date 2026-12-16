"""EMDS-7 only. Work on the archive in the Colab VM, never extract the images to Drive."""
import csv
import hashlib
import io
import json
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from pathlib import Path

from PIL import Image


# Provisional mapping by the authors' table 1 and the exact label counts.
# Exclude rotifers, ciliate, and ambiguous 'diversicornis' as well as unknown.
# Remaining codes are review candidates, not curated phytoplankton ground truth.
EXCLUDE = {'G012', 'G013', 'G030', 'G037', 'G038', 'G039'}
KNOWN = {f'G{i:03d}' for i in range(1, 42)}
ALGAE = KNOWN - EXCLUDE


def inspect_xml(data, filename, size):
    if len(data) > 4000000 or b'<!' in data.replace(b'\0', b''):
        raise ValueError('unsafe_xml')
    root = ET.fromstring(data)
    for element in root.iter():
        element.tag = element.tag.lower()
    if root.tag != 'annotation':
        raise ValueError('not_voc')
    w, h = size
    problems, raw, valid = Counter(), Counter(), Counter()
    if (root.findtext('size/width'), root.findtext('size/height')) != (str(w), str(h)):
        problems['size_mismatch'] += 1
    xml_stem = Path(root.findtext('filename','').strip().replace('\\','/')).stem
    stem = Path(filename).stem.casefold()
    legacy = xml_stem.casefold().startswith('emds6-') and stem.startswith('emds7-')
    # Only the release prefix can be normalized. Never infer a new category or index.
    prefix_only = legacy and xml_stem[6:].casefold() == stem[6:]
    if xml_stem.casefold() != stem and not prefix_only:
        problems['filename_mismatch'] += 1
    seen, small = {}, Counter()
    for obj in root.findall('object'):
        label = obj.findtext('name','').strip().upper()
        raw[label] += 1
        if label not in KNOWN and label != 'UNKNOWN':
            problems['unexpected_label'] += 1
            continue
        if obj.findtext('difficult','0').strip().lower() in ('1','true','yes'):
            problems['difficult'] += 1
            continue
        if obj.findtext('truncated','0').strip() == '1':
            problems['truncated'] += 1
        try:
            box = tuple(int(obj.findtext('bndbox/'+k,'')) for k in ('xmin','ymin','xmax','ymax'))
        except ValueError:
            problems['invalid_coord'] += 1
            continue
        x, y, r, b = box
        if not (0 <= x < r <= w and 0 <= y < b <= h):
            problems['invalid_box'] += 1
            continue
        if box in seen:
            problems['duplicate_box' if seen[box] == label else 'conflict'] += 1
            continue
        seen[box] = label
        valid[label] += 1
        if (r-x+1) * (b-y+1) * 100 < w*h:
            small[label] += 1
    return dict(file=filename, legacy_prefix_only=prefix_only, width=w, height=h, raw=sum(raw.values()),
                unknown_raw=raw['UNKNOWN'], valid=sum(valid.values()),
                known=sum(valid[k] for k in KNOWN), known_classes=len(KNOWN & valid.keys()),
                candidates=sum(valid[k] for k in ALGAE), classes=len(ALGAE & valid.keys()),
                small=sum(small[k] for k in ALGAE), small_classes=len(ALGAE & small.keys()),
                raw_labels=dict(raw), labels=dict(valid), issues=dict(problems))


def inventory(z, suffix):
    files = {}
    for obj in z.infolist():
        path = Path(obj.filename)
        if path.suffix.lower() == suffix:
            key = path.stem.casefold()
            if key in files:
                raise ValueError(f'Duplicate {suffix} stem {key}')
            files[key] = obj
    return files


def audit(archive, dest):
    rows, errors = [], {}
    with zipfile.ZipFile(archive) as z:
        photos, ann = inventory(z,'.png'), inventory(z,'.xml')
        for i,key in enumerate(sorted(ann.keys() & photos.keys()),1):
            try:
                if ann[key].file_size > 4000000 or photos[key].file_size > 100000000:
                    raise ValueError('oversize member')
                with Image.open(io.BytesIO(z.read(photos[key]))) as im:
                    im.load()
                    row = inspect_xml(z.read(ann[key]),Path(photos[key].filename).name,im.size)
                    ph = hashlib.sha256(im.convert('RGB').tobytes()).hexdigest()
                row['pixels_sha256'] = ph
                rows.append(row)
            except (OSError, ValueError, LookupError, ET.ParseError, zipfile.BadZipFile) as e:
                errors[key] = str(e)
            if i%500 == 0:
                print('Checked',i,'pairs',flush=True)
    return write_report(photos, ann, rows, errors, dest)


def write_report(photos, ann, rows, errors, dest):
    labels, issues = Counter(), Counter()
    pixels = Counter(r['pixels_sha256'] for r in rows)
    for row in rows:
        labels.update(row['raw_labels'])
        issues.update(row['issues'])
        row['pixel_group_size'] = pixels[row['pixels_sha256']]
    multi = [r for r in rows if r['candidates'] >= 2]
    priority = [r for r in multi if r['classes']>=2 and not r['issues'] and r['pixel_group_size']==1]
    report = dict(archive='https://doi.org/10.6084/m9.figshare.16869571',
                  images=len(photos),xml=len(ann),checked=len(rows),errors=errors,
                  legacy_prefix_only=sum(r['legacy_prefix_only'] for r in rows),
                  unpaired=sorted(ann.keys() ^ photos.keys()),labels=labels,issues=issues,
                  extra_pixel_duplicates=len(rows)-len(pixels),raw=sum(labels.values()),
                  unknown=labels['UNKNOWN'],excluded_codes=sorted(EXCLUDE),
                  valid_candidates=sum(r['candidates'] for r in rows),
                  raw_multibox=sum(r['raw']>=2 for r in rows),
                  known_multibox=sum(r['known']>=2 for r in rows),
                  multi_with_unknown=sum(r['unknown_raw']>0 for r in multi),
                  multi_clean_no_unknown=sum(not r['unknown_raw'] and not r['issues']
                                             and r['pixel_group_size']==1 for r in multi),
                  priority_no_unknown=sum(not r['unknown_raw'] for r in priority),
                  candidate_multiclass=sum(r['classes']>=2 for r in rows),
                  two_small=sum(r['small']>=2 for r in rows),
                  two_small_multiclass=sum(r['small']>=2 and r['classes']>=2 for r in rows),
                  at_least={n:sum(r['candidates']>=n for r in rows) for n in (1,2,3,5,10,20)},
                  priority=len(priority))
    dest.mkdir(parents=True,exist_ok=True)
    if not rows:
        raise RuntimeError(str(errors)[:400] or 'No matching images and annotations')
    for title, subset in [('fields',rows),('review_multibox',multi),('priority_multiclass',priority)]:
        with (dest/(title+'.csv')).open('w',encoding='utf-8-sig',newline='') as stream:
            writer = csv.DictWriter(stream,fieldnames=rows[0].keys())
            writer.writeheader()
            for row in subset:
                writer.writerow({k:json.dumps(v,sort_keys=True) if isinstance(v,dict) else v
                                 for k,v in row.items()})
    (dest/'summary.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report)[:2200])
    return report
