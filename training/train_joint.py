"""Quota-conscious AquaScope v3 training. v2 scripts and weights stay independent."""
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import time
import zipfile

import numpy as np
import torch
from torch import nn
from torchvision import models
from torchvision.ops import nms
from PIL import Image

CLASSIFIERS = ('resnet18','mobilenet_v3_large','efficientnet_b0')
DETECTOR = 'fasterrcnn_mobilenet_v3_large_fpn'
WEIGHTS = dict(zip((*CLASSIFIERS,DETECTOR),(
    models.ResNet18_Weights.DEFAULT,models.MobileNet_V3_Large_Weights.DEFAULT,
    models.EfficientNet_B0_Weights.DEFAULT,models.detection.FasterRCNN_MobileNet_V3_Large_FPN_Weights.DEFAULT)))


def log(*args):
    print(*args,flush=True)


def hash_file(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def save(obj,path):
    part = path.with_suffix('.tmp')
    if path.suffix=='.json':
        part.write_text(json.dumps(obj,ensure_ascii=False,indent=1))
    else:
        torch.save(obj,part)
    part.replace(path)


def stage(data,work,name,digest):
    target=work/name
    target.parent.mkdir(exist_ok=True,parents=True)
    if not target.exists() or not hash_file(target).startswith(digest):
        shutil.copyfile(data/name,target)
        if not hash_file(target).startswith(digest):
            raise IOError(name)
    return target


def network(name,num_classes,pretrained=True):
    w = WEIGHTS[name] if pretrained else None
    if name==DETECTOR:
        net = models.detection.fasterrcnn_mobilenet_v3_large_fpn(
            weights=w,weights_backbone=None,min_size=640,max_size=960,
            trainable_backbone_layers=2 if pretrained else None,
            rpn_pre_nms_top_n_train=1000,rpn_post_nms_top_n_train=500,
            rpn_pre_nms_top_n_test=500,rpn_post_nms_top_n_test=250,
            box_score_thresh=.03,box_detections_per_img=100)
        head = net.roi_heads.box_predictor
        net.roi_heads.box_predictor = models.detection.faster_rcnn.FastRCNNPredictor(
            head.cls_score.in_features,num_classes+1)
        return net
    net = models.get_model(name,weights=w)
    if name=='resnet18':
        net.fc = nn.Linear(net.fc.in_features,num_classes)
    else:
        net.classifier[-1] = nn.Linear(net.classifier[-1].in_features,num_classes)
    return net


def cache_crops(path,rows):
    y = [o['category']-1 for r in rows for o in r['objects']]
    mask = [r['split'] for r in rows for _ in r['objects']]
    images = np.fromfile(path,dtype=np.uint8).reshape(len(y),160,160,3)
    x = torch.from_numpy(images).to('cuda')
    return (x,torch.tensor(y,device='cuda'),
            {s:torch.tensor([i for i,k in enumerate(mask) if s==k],device='cuda')
             for s in ('train','val')})


def classify(net,data,n):
    x,y,ids = data
    counts = torch.bincount(y[ids['train']],minlength=n)
    if (counts==0).any():
        raise ValueError('Missing training class')
    loss_fn = nn.CrossEntropyLoss(weight=counts.float().rsqrt())
    mean = x.new_tensor([.485,.456,.406],dtype=torch.float32)
    scale = x.new_tensor([.229,.224,.225],dtype=torch.float32)
    def batch(idx,aug):
        z = x.index_select(0,idx)
        if aug:
            for dim in (1,2):
                z=torch.where(torch.rand((len(idx),1,1,1),device='cuda')<.5,z.flip(dim),z)
        return ((z.float()/255-mean)/scale).permute(0,3,1,2)
    def train(opt,scaler):
        net.train()
        shuffled=ids['train'][torch.randperm(len(ids['train']),device='cuda')]
        losses=[]
        for idx in shuffled.split(256):
            opt.zero_grad(set_to_none=True)
            with torch.autocast('cuda',dtype=torch.bfloat16):
                loss=loss_fn(net(batch(idx,True)),y[idx])
            loss.backward()
            opt.step()
            losses.append(loss.detach())
        return torch.stack(losses).mean().item()
    @torch.inference_mode()
    def validate():
        net.eval()
        with torch.autocast('cuda',dtype=torch.bfloat16):
            pred=torch.cat([net(batch(idx,False)).argmax(1) for idx in ids['val'].split(256)])
        cm=torch.bincount(y[ids['val']]*n+pred,minlength=n*n).reshape(n,n).float()
        support=cm.sum(1)
        f1=2*cm.diag()/(support+cm.sum(0)).clamp(min=1)
        return dict(macro_f1=f1[support>0].mean().item(),accuracy=(cm.diag().sum()/cm.sum()).item(),
                    supported_classes=int((support>0).sum()))
    return train,validate


def detector_data(path,rows):
    # Decode once during classification. Keep resized uint8 images in host RAM.
    splits = {'train':[], 'val':[]}
    with zipfile.ZipFile(path) as z:
        for r in rows:
            if r['split'] not in splits:
                continue
            with Image.open(io.BytesIO(z.read(str(r['id'])))) as im:
                a=np.array(im.convert('RGB'))
            h,w=a.shape[:2]
            sx,sy=w/r['width'],h/r['height']
            boxes=torch.tensor([o['box'] for o in r['objects']],dtype=torch.float32)*torch.tensor([sx,sy,sx,sy])
            labels=torch.tensor([2 if o['category']==2 else 1 for o in r['objects']])
            splits[r['split']].append((torch.from_numpy(a).permute(2,0,1),boxes,labels))
    for batch in splits.values():
        batch.sort(key=lambda t:t[0].size(1)/t[0].size(2))
    return splits


def detection(net,data):
    import random
    from torchvision.ops import box_iou
    def batches(split):
        rows=data[split]
        starts=list(range(0,len(rows),12))
        if split=='train':
            random.shuffle(starts)
        for start in starts:
            xs,ts=[],[]
            for img,boxes,labels in rows[start:start+12]:
                x=img.cuda(non_blocking=True).float()/255
                b=boxes.cuda(non_blocking=True)
                if split=='train' and random.random()<.5:
                    x=x.flip(-1)
                    b[:,[0,2]]=x.shape[-1]-b[:,[2,0]]
                xs.append(x)
                ts.append({'boxes':b,'labels':labels.cuda(non_blocking=True)})
            yield xs,ts
    def train(opt,scaler):
        net.train()
        losses=[]
        for xs,ts in batches('train'):
            opt.zero_grad(set_to_none=True)
            with torch.autocast('cuda',dtype=torch.bfloat16):
                loss=sum(net(xs,ts).values())
            loss.backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(),5.,error_if_nonfinite=True)
            opt.step()
            losses.append(loss.detach())
        return torch.stack(losses).mean().item()
    @torch.inference_mode()
    def validate():
        net.eval()
        ranks=[]
        total=error=tp=fp=0
        for xs,ts in batches('val'):
            with torch.autocast('cuda',dtype=torch.bfloat16):
                preds=net(xs)
            for t,p in zip(ts,preds):
                truth=t['boxes'][t['labels']==1].cpu()
                keep=p['labels']==1
                boxes=p['boxes'][keep].float().cpu()
                scores=p['scores'][keep].float().cpu()
                total+=len(truth)
                error+=abs(int((scores>=.5).sum())-len(truth))
                overlap=box_iou(boxes,truth)
                for i,score in enumerate(scores.tolist()):
                    hit=False
                    if len(truth):
                        val,j=overlap[i].max(0)
                        if val>=.5:
                            overlap[:,j]=-1
                            hit=True
                    ranks.append((score,hit))
                    if score>=.5:
                        tp+=int(hit)
                        fp+=int(not hit)
        hits=np.array([h for _,h in sorted(ranks,key=lambda t:-t[0])],dtype=float)
        prec=hits.cumsum()/np.arange(1,len(hits)+1)
        ap=float(np.sum(hits*np.maximum.accumulate(prec[::-1])[::-1])/total)
        return dict(ap50=ap, count_mae=error/len(data['val']),precision=tp/max(1,tp+fp),
                    recall=tp/total, false_positives=fp)
    return train,validate


def fit(name,cached,root,meta,signature,deadline):
    import random
    detect=name==DETECTOR
    metric='ap50' if detect else 'macro_f1'
    folder=root/name
    folder.mkdir(exist_ok=True,parents=True)
    history_file=folder/'validation.json'
    if (folder/'finished.json').exists():
        if json.loads((folder/'finished.json').read_text())['dataset']!=signature:
            raise ValueError('Run id already used for a different split')
        log(name,'already complete')
        return
    epochs=5 if detect else 8
    classes=['target','non-target'] if detect else meta['classes']
    torch.manual_seed(20261215)
    net=network(name,len(classes)).cuda()
    if not detect:
        net.to(memory_format=torch.channels_last)
    opt=torch.optim.AdamW([p for p in net.parameters() if p.requires_grad],
                          lr=.00035 if detect else .0007,weight_decay=.0001,fused=True)
    scheduler=torch.optim.lr_scheduler.CosineAnnealingLR(opt,T_max=epochs,eta_min=.000025)
    train,validate=detection(net,cached) if detect else classify(net,cached,len(classes))
    history=[]
    last=folder/'last.pt'
    if last.exists():
        state=torch.load(last,map_location='cpu',weights_only=True)
        if state['dataset']!=signature or state['classes']!=classes:
            raise ValueError('Split mismatch')
        net.load_state_dict(state['model'])
        opt.load_state_dict(state['optimizer'])
        scheduler.load_state_dict(state['scheduler'])
        history=state['history']
        del state
    best=max((h[metric] for h in history),default=-1)
    for epoch in range(len(history)+1,epochs+1):
        if time.monotonic()>=deadline:
            raise TimeoutError('Time budget reached at an epoch boundary')
        now=time.monotonic()
        torch.manual_seed(20261215+epoch)
        random.seed(20261215+epoch)
        loss=train(opt,None)
        if not np.isfinite(loss):
            raise ValueError('Nonfinite training loss')
        scheduler.step()
        scores=validate()
        row=dict(epoch=epoch,loss=loss,**scores,seconds=round(time.monotonic()-now,2))
        history.append(row)
        log(name,epoch,metric,round(scores[metric],4),'loss',round(loss,4),'sec',row['seconds'])
        weights=dict(model=net.state_dict(),name=name,classes=classes,epoch=epoch,dataset=signature)
        if scores[metric]>best:
            best=scores[metric]
            save(weights,folder/'best.pt')
        save(history,history_file)
        if epoch%2==0 or epoch==epochs:
            save(dict(**weights,history=history,optimizer=opt.state_dict(),scheduler=scheduler.state_dict()),last)
        if epoch>=3 and max(h[metric] for h in history[-2:])<=max(h[metric] for h in history[:-2])+.001:
            break
    save(dict(best=max(history,key=lambda h:h[metric]),epochs=len(history),dataset=signature),
         folder/'finished.json')


def run(project,minutes=12):
    from concurrent.futures import ThreadPoolExecutor
    if not torch.cuda.is_available() or not torch.cuda.is_bf16_supported():
        raise RuntimeError('Select a BF16 GPU in Colab')
    started=time.monotonic()
    log('Device',torch.cuda.get_device_name(0))
    torch.backends.cuda.matmul.allow_tf32=True
    torch.backends.cudnn.allow_tf32=True
    root=project/'runs'/'joint-03'
    root.mkdir(exist_ok=True,parents=True)
    data=project/'data'/'joint-v3'
    work=Path('/content/aq-v3')
    meta=json.loads((data/'joint-v3.json').read_text())
    signature=hash_file(data/'joint-v3.json')
    def get_detector():
        path=stage(data,work,'frames.zip',meta['sha256']['frames.zip'])
        return detector_data(path,meta['images'])
    def get_weights():
        for w in WEIGHTS.values():
            name=w.url.rsplit('/',1)[1]
            stage(data/'weights',Path(torch.hub.get_dir())/'checkpoints',name,name.rsplit('-',1)[1].split('.')[0])
    with ThreadPoolExecutor(2) as pool:
        weights=pool.submit(get_weights)
        frames=pool.submit(get_detector)
        crops=cache_crops(stage(data,work,'crops.bin',meta['sha256']['crops.bin']),meta['images'])
        weights.result()
        for name in (*CLASSIFIERS,DETECTOR):
            log('Start',name)
            fit(name,frames.result() if name==DETECTOR else crops,root,meta,signature,started+60*minutes)
            torch.cuda.empty_cache()
    summary={m:json.loads((root/m/'finished.json').read_text()) for m in (*CLASSIFIERS,DETECTOR)}
    save(summary,root/'summary.json')
    log('Complete',round(time.monotonic()-started,1),'seconds')
    return summary
