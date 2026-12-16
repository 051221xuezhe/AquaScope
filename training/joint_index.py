"""Verify the two independent data bundles without starting any model."""
import csv
import json
import zipfile
from collections import Counter


def verify_joint(base):
    with zipfile.ZipFile(base/'fmpd-v1.zip') as z:
        fresh=json.loads(z.read('index.json'))
    with zipfile.ZipFile(base/'pmid1770-v1.zip') as z:
        sea=json.loads(z.read('marine.json'))
        sea_files=set(z.namelist())
    if len(sea['images'])!=1770 or any(i['split']!='train' for i in sea['images']):
        raise ValueError('Unexpected marine splits')
    for im in sea['images']:
        if f"images/{im['id']}.jpg" not in sea_files:
            raise ValueError(im['file_name'])
        for o in im['objects']:
            if (f"crops/{o['id']}.png" not in sea_files or o['category']<6 or
                    sea['classes'][o['category']-6]!=o['label']):
                raise ValueError(o['id'])
    joint=fresh['images']+sea['images']
    sizes=Counter(i['split'] for i in joint)
    counts=Counter(i['split'] for i in joint for o in i['objects'])
    if len({i['id'] for i in joint})!=len(joint):
        raise ValueError('Image ID collision')
    if len({o['id'] for i in joint for o in i['objects']})!=sum(counts.values()):
        raise ValueError('Crop ID collision')
    if sizes!={'train':1941,'val':57,'test':57,'negative_check':8} or counts['train']!=5714:
        raise ValueError('Wrong joint split counts')
    with (base/'joint-v1.csv').open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.writer(f)
        w.writerow(['source','id','file_name','split','source_split','boxes','category_ids'])
        for i in joint:
            w.writerow([i.get('source','FMPD'),i['id'],i['file_name'],i['split'],i.get('source_split',''),
                        len(i['objects']),' '.join(str(o['category']) for o in i['objects'])])
    print('Combined index verified',sizes,counts,'Classes',len(fresh['classes'])+len(sea['classes']))
