"""Pair screened FMPD fields with PMID2019 VOC images. Python 3.8+ and Pillow.

python pair_fields.py path/to/PMID2019 --out pairs.csv
Use the FMPD index in data/manifests/. Candidate list only.
No data is downloaded. No files are moved. Check for near-duplicates,
same-slide leakage and incomplete labels before choosing a final split.
"""
from pathlib import Path
from collections import Counter
import argparse
import csv
import hashlib
import random
import xml.etree.ElementTree as ET
from PIL import Image


def inspect_pair(xml, image):
    if xml.stat().st_size > 4000000:
        raise ValueError("oversize_xml")
    buf = xml.read_bytes()
    if b'<!' in buf.upper() and (b'DOCTYPE' in buf.upper() or b'ENTITY' in buf.upper()):
        raise ValueError("unsupported_xml")
    root = ET.fromstring(buf)
    if root.tag != 'annotation':
        raise ValueError("not_voc")
    name = root.findtext('filename', '').strip()
    if name and Path(name.replace(chr(92), '/')).stem.lower() != image.stem.lower():
        raise ValueError("filename_mismatch")
    with Image.open(image) as im:
        w, h = im.size
        im.verify()
    if (w, h) != (int(root.findtext('size/width','0')), int(root.findtext('size/height','0'))):
        raise ValueError("size_mismatch")
    boxes = {}
    for obj in root.findall('object'):
        category = obj.findtext('name','').strip()
        x,y,r,b = [int(float(obj.findtext('bndbox/' + k, '-1')))
                   for k in ('xmin','ymin','xmax','ymax')]
        if not category or not (0 <= x < r <= w and 0 <= y < b <= h):
            raise ValueError("invalid_annotation")
        if obj.findtext('difficult','0').strip() == '1':
            continue
        boxes[x,y,r,b] = (r-x+1)*(b-y+1)
    small = sum(area*100 < w*h for area in boxes.values())
    return small, len(boxes)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('root', type=Path)
    p.add_argument('--out', type=Path, default=Path('pairs.csv'))
    p.add_argument('--seed', type=int, default=42)
    args = p.parse_args()
    if not args.root.is_dir():
        p.error('Provide an extracted VOC directory containing JPEGImages and Annotations.')
    with (Path(__file__).resolve().parents[1] / 'data/manifests/FMPD-field-audit.csv').open(encoding='utf-8-sig') as f:
        fresh = [r for r in csv.DictReader(f) if r['eligible']=='1']
    files = sorted(f for f in args.root.rglob('*') if f.is_file())
    photos = {}
    for f in files:
        if f.suffix.lower() in {'.jpg','.jpeg','.png','.tif','.tiff'}:
            photos.setdefault(f.stem.lower(), []).append(f)
    stats, sea, seen = Counter(), [], set()
    for xml in files:
        if xml.suffix.lower()!='.xml':
            continue
        candidates = photos.get(xml.stem.lower(), [])
        if len(candidates)!=1:
            stats['missing_or_ambiguous_image'] += 1
            continue
        photo = candidates[0]
        try:
            small, total = inspect_pair(xml, photo)
            if small < 2:
                stats['below_threshold'] += 1
                continue
            digest = hashlib.sha256(photo.read_bytes()).digest()
            if digest in seen:
                stats['duplicate_image'] += 1
                continue
            seen.add(digest)
            sea.append((small,total,photo.relative_to(args.root).as_posix(),xml.relative_to(args.root).as_posix()))
        except (ValueError, OSError, ET.ParseError, Image.DecompressionBombError) as err:
            stats[type(err).__name__] += 1
    print('Eligible fresh:',len(fresh),'eligible marine candidates:',len(sea),'excluded:',dict(stats))
    if not sea:
        p.error('No eligible marine samples. No pairs written.')
    rng = random.Random(args.seed)
    rng.shuffle(fresh)
    rng.shuffle(sea)
    n = min(len(fresh), len(sea))
    fresh = sorted(fresh[:n],key=lambda r: -int(r['small_boxes']))
    with args.out.open('x', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['fresh_file','fresh_split','fresh_small','marine_image','marine_xml','marine_small','marine_total','review'])
        for field in fresh:
            k = int(field['small_boxes'])
            a = min(sea,key=lambda row:abs(row[0]-k))
            sea.remove(a)
            writer.writerow([field['file_name'],field['split'],k,a[2],a[3],a[0],a[1],'required'])
    print(n, 'candidate pairs. Do not treat as a train/test split. Verify source groups separately.')


if __name__ == '__main__':
    main()
