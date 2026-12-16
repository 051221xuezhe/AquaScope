"""One locked CPU evaluation of joint-03. Operate on the Colab cache, not raw datasets."""
import io
import json
import zipfile
from collections import defaultdict
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from torchvision.ops import box_iou
from torchvision.transforms.functional import pil_to_tensor
import train_joint as tj


def load_locked(name, work, data, meta, signature, checkpoint):
    path = work/(name+'.pt')
    if tj.hash_file(path) != checkpoint['sha256']:
        raise ValueError('Checkpoint hash mismatch')
    state = torch.load(path, map_location='cpu', weights_only=True)
    detector = name == tj.DETECTOR
    classes = ['target','non-target'] if detector else meta['classes']
    if (state['dataset'] != signature or state['epoch'] != checkpoint['epoch']
            or state['classes'] != classes or state['name'] != name):
        raise ValueError('Checkpoint does not match locked configuration')
    if detector:
        filename = tj.WEIGHTS[name].url.rsplit('/',1)[1]
        tj.stage(data/'weights',Path(torch.hub.get_dir())/'checkpoints',filename,
                 filename.rsplit('-',1)[1].split('.')[0])
    net = tj.network(name,len(classes),pretrained=detector)
    net.load_state_dict(state['model'],strict=True)
    return net.eval()


def classify_test(net, crops, meta):
    records = [(r['split'],o['category']-1) for r in meta['images'] for o in r['objects']]
    images = np.memmap(crops,dtype=np.uint8,mode='r',shape=(len(records),160,160,3))
    idx = np.array([i for i,(split,_) in enumerate(records) if split=='test'])
    assert len(idx)==1307
    n=len(meta['classes'])
    truth=torch.tensor([records[i][1] for i in idx])
    pred=[]
    for start in range(0,len(idx),32):
        x=torch.from_numpy(images[idx[start:start+32]]).float()/255
        x=(x-torch.tensor([.485,.456,.406]))/torch.tensor([.229,.224,.225])
        pred.append(net(x.permute(0,3,1,2)).argmax(1))
    matrix=torch.bincount(truth*n+torch.cat(pred),minlength=n*n).reshape(n,n)
    support=matrix.sum(1)
    f1=2*matrix.diag()/(support+matrix.sum(0)).clamp(min=1)
    return dict(accuracy=matrix.diag().sum().item()/len(idx),macro_f1=f1[support>0].mean().item(),
                boxes=len(idx),classes=int((support>0).sum()),confusion=matrix.tolist())


def match_image(r, pred):
    truth=[o['box'] for o in r['objects'] if o['category']!=2]
    distractors=[o['box'] for o in r['objects'] if o['category']==2]
    keep=pred['labels']==1
    boxes=pred['boxes'][keep]
    scores=pred['scores'][keep]
    overlap=box_iou(boxes,torch.tensor(truth,dtype=torch.float32).reshape(-1,4))
    nuisance=box_iou(boxes,torch.tensor(distractors,dtype=torch.float32).reshape(-1,4))
    ranks=[]
    for i in scores.argsort(descending=True).tolist():
        hit=False
        if truth:
            value,j=overlap[i].max(0)
            if value>=.5:
                overlap[:,j]=-1
                hit=True
        ranks.append((float(scores[i]),hit,not hit and bool((nuisance[i]>=.5).any())))
    return dict(id=r['id'],source=r['source'],actual=len(truth),distractors=len(distractors),
                ranks=ranks,predicted=sum(s>=.50 for s,_,_ in ranks))


def summarize_detection(rows):
    ranks=sorted((item for r in rows for item in r['ranks']),key=lambda t:-t[0])
    total=sum(r['actual'] for r in rows)
    hits=np.asarray([t[1] for t in ranks],dtype=float)
    precision=hits.cumsum()/np.arange(1,len(hits)+1)
    area=float((hits*np.maximum.accumulate(precision[::-1])[::-1]).sum())
    selected=[t for t in ranks if t[0]>=.50]
    tp=sum(t[1] for t in selected)
    return dict(images=len(rows),targets=total,predicted=len(selected),tp=tp,fp=len(selected)-tp,
                fn=total-tp,ap50=area/total if total else None,
                precision=tp/len(selected) if selected else None,recall=tp/total if total else None,
                count_mae=sum(abs(r['predicted']-r['actual']) for r in rows)/len(rows),
                distractors=sum(r['distractors'] for r in rows),distractor_fp=sum(t[2] for t in selected),
                images_with_predictions=sum(r['predicted']>0 for r in rows))


@torch.inference_mode()
def evaluate_joint(project,work,checkpoints,status):
    data=project/'data/joint-v3'
    index=data/'joint-v3.json'
    signature=tj.hash_file(index)
    meta=json.loads(index.read_text())
    rows=[r for r in meta['images'] if r['split'] in ('test','negative_check')]
    assert len(rows)==341 and len({r['id'] for r in rows})==341
    assert not {r['group'] for r in rows} & {r['group'] for r in meta['images'] if r['split'] in ('train','val')}
    result=dict(dataset=signature,checkpoints=checkpoints,classification={},threshold=.5,iou=.5)
    for name in tj.CLASSIFIERS:
        status['model']=name
        model=load_locked(name,work,data,meta,signature,checkpoints[name])
        result['classification'][name]=classify_test(model,work/'crops.bin',meta)
        status[name]=round(result['classification'][name]['macro_f1'],4)
    status['model']=tj.DETECTOR
    model=load_locked(tj.DETECTOR,work,data,meta,signature,checkpoints[tj.DETECTOR])
    groups=defaultdict(list)
    with zipfile.ZipFile(work/'frames.zip') as z:
        for i,r in enumerate(rows,1):
            with Image.open(io.BytesIO(z.read(str(r['id'])))) as image:
                x=pil_to_tensor(image.convert('RGB')).float()/255
            pred=model([x])[0]
            pred['boxes']*=torch.tensor([r['width']/x.shape[2],r['height']/x.shape[1]]*2)
            record=match_image(r,pred)
            groups[r['split']].append(record)
            if r['split']=='test':
                groups[r['source']].append(record)
            status['images']=i
    assert len(groups['test'])==333 and len(groups['negative_check'])==8
    result['detection']={k:summarize_detection(v) for k,v in groups.items()}
    result['counts']=[{k:v for k,v in r.items() if k!='ranks'} for s in ('test','negative_check') for r in groups[s]]
    result['classes']=meta['classes']
    dest=project/'runs/joint-03/test-evaluation.json'
    if dest.exists() and json.loads(dest.read_text())!=result:
        raise FileExistsError(dest)
    tj.save(result,dest)
    assert json.loads(dest.read_text())==result
    status['model']='complete'
    return result
