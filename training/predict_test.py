"""Run the saved joint-03 detector on the six fixed preview IDs. No truth boxes used."""
import base64
import hashlib
import io
import json
import zipfile
from pathlib import Path

import torch
from PIL import Image
from torchvision.transforms.functional import pil_to_tensor

import train_joint as tj


EXAMPLES = (134, 290, 107014, 100799, 200754, 200811)
THRESHOLD = .50


@torch.inference_mode()
def predict(project, archive):
    index = project/'data/joint-v3/joint-v3.json'
    folder = project/'runs/joint-03'/tj.DETECTOR
    record = json.loads((folder/'finished.json').read_text())
    model_path = folder/'best.pt'
    weights = torch.load(model_path, map_location='cpu', weights_only=True)
    if (weights['name'] != tj.DETECTOR or weights['classes'] != ['target','non-target']
            or weights['dataset'] != tj.hash_file(index) or weights['dataset'] != record['dataset']
            or weights['epoch'] != record['best']['epoch']):
        raise ValueError('Model, best epoch or dataset mismatch')
    # Match training-time FrozenBatchNorm and architecture before loading fine-tuned weights.
    name = tj.WEIGHTS[tj.DETECTOR].url.rsplit('/',1)[-1]
    tj.stage(index.parent/'weights',Path(torch.hub.get_dir())/'checkpoints',name,
             name.rsplit('-',1)[1].split('.')[0])
    model = tj.network(tj.DETECTOR, 2, pretrained=True)
    model.load_state_dict(weights['model'],strict=True)
    model.eval()
    test = {r['id']:r['source'] for r in json.loads(index.read_text())['images'] if r['split']=='test'}
    assert set(EXAMPLES) <= test.keys()
    results = {}
    with zipfile.ZipFile(archive) as z:
        for iid in EXAMPLES:
            with Image.open(io.BytesIO(z.read(str(iid)))) as image:
                rgb = image.convert('RGB')
            x = pil_to_tensor(rgb).float().div_(255)
            pred = model([x])[0]
            objects = []
            for label, score, box in zip(pred['labels'],pred['scores'],pred['boxes']):
                if score.item() < THRESHOLD:
                    continue
                objects.append(dict(label=weights['classes'][label.item()-1],
                                    score=score.item(),xyxy=box.tolist()))
            # Only the six compressed views and detector outputs leave the runtime.
            buf=io.BytesIO()
            rgb.save(buf,format='JPEG',quality=86,optimize=True)
            payload=buf.getvalue()
            results[iid]=dict(id=iid,source=test[iid],model=weights['name'],epoch=weights['epoch'],
                              width=rgb.width,height=rgb.height,threshold=THRESHOLD,boxes=objects,
                              jpeg=base64.b64encode(payload).decode('ascii'),
                              sha=hashlib.sha256(payload).hexdigest())
    return results
