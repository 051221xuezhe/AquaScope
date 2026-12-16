"""AquaScope A100 training. Opt-in only, with separate resume state for each network."""
import argparse
import json
import random
from pathlib import Path

import torch
import torchvision
from PIL import Image
from torch import nn
from torch.utils.data import DataLoader, Dataset
from torchvision import models, transforms as T
from torchvision.models.detection.faster_rcnn import FastRCNNPredictor
from torchvision.ops import nms

from fmpd import NAMES as FRESH_NAMES, NON_TARGET, stage
from pmid_pack import stage_marine
from metrics import classification, detection

DETECTOR = "fasterrcnn"
NAMES = FRESH_NAMES.copy()
MODELS = ["resnet18", "mobilenet_v3_large", "efficientnet_b0", DETECTOR]


class Samples(Dataset):
    def __init__(self, root, images, split, detect):
        self.root, self.detect, self.augment = root, detect, split == "train"
        self.images = [i for i in images if i["split"] == split]
        self.crops = [o for i in self.images for o in i["objects"]]
        aug = [T.RandomHorizontalFlip(), T.RandomVerticalFlip(), T.ColorJitter(0.1, 0.1)] if self.augment else []
        self.transform = T.Compose(aug + [
            T.ToTensor(), T.Normalize((.485, .456, .406), (.229, .224, .225))])

    def __len__(self):
        return len(self.images if self.detect else self.crops)

    def __getitem__(self, idx):
        if not self.detect:
            obj = self.crops[idx]
            with Image.open(self.root / f"crops/{obj['id']}.png") as crop:
                return self.transform(crop.convert("RGB")), obj["category"]-1
        im = self.images[idx]
        ext = {"PMID2019":"jpg", "EMDS-7":"png"}.get(im.get("source"), "tif")
        with Image.open(self.root / f"images/{im['id']}.{ext}") as image:
            x = T.functional.pil_to_tensor(image.convert("RGB"))
        boxes = torch.tensor([o["box"] for o in im["objects"]], dtype=torch.float32).reshape(-1, 4)
        labels = torch.tensor([o["category"] for o in im["objects"]], dtype=torch.long)
        if self.augment and random.random() < .5:
            x = x.flip(-1)
            boxes[:, [0, 2]] = x.shape[-1] - boxes[:, [2, 0]]
        return x, {"boxes": boxes, "labels": labels, "image_id": im["id"]}


def collate(batch):
    return tuple(zip(*batch))


def network(name, pretrained):
    weights = "DEFAULT" if pretrained else None
    if name == DETECTOR:
        model = models.detection.fasterrcnn_resnet50_fpn_v2(
            weights=weights, weights_backbone=None, min_size=1024, max_size=1536,
            box_score_thresh=.01, box_detections_per_img=200)
        features = model.roi_heads.box_predictor.cls_score.in_features
        model.roi_heads.box_predictor = FastRCNNPredictor(features, len(NAMES)+1)
    else:
        model = models.get_model(name, weights=weights)
        if name == "resnet18":
            model.fc = nn.Linear(model.fc.in_features, len(NAMES))
        else:
            model.classifier[-1] = nn.Linear(model.classifier[-1].in_features, len(NAMES))
    return model


def detector_input(batch):
    return [x.cuda(non_blocking=True).float().div_(255) for x in batch]


@torch.inference_mode()
def evaluate(model, loader, detect):
    model.eval()
    if detect:
        images = {im["id"]: im for im in loader.dataset.images}
        records = []
        for xs, targets in loader:
            outputs = model(detector_input(xs))
            for target, pred in zip(targets, outputs):
                keep = pred["labels"] != NON_TARGET
                boxes, scores = pred["boxes"][keep], pred["scores"][keep]
                # The same object may receive predictions for several phytoplankton classes.
                ids = nms(boxes, scores, .5)
                pairs = list(zip(scores[ids].tolist(), boxes[ids].tolist()))
                records.append((images[target["image_id"]], pairs))
        return detection(records)
    matrix = torch.zeros((len(NAMES), len(NAMES)), dtype=torch.long)
    for xs, ys in loader:
        pred = model(xs.cuda(non_blocking=True)).argmax(1).cpu()
        matrix += torch.bincount(ys * len(NAMES) + pred, minlength=len(NAMES)**2).view_as(matrix)
    return classification(matrix.tolist(), NAMES)


def save(path, payload):
    tmp = path.with_suffix(".tmp")
    torch.save(payload, tmp)
    tmp.replace(path)


def fit(name, data, root, config, args):
    detect = name == DETECTOR
    folder = args.drive / "runs" / args.run / name
    folder.mkdir(parents=True, exist_ok=True)
    best, last = folder / "best.pt", folder / "last.pt"
    epochs = args.det_epochs if detect else args.epochs
    batch = args.det_batch if detect else args.batch
    metric = "ap50" if detect else "macro_f1"
    cfg = dict(config, model=name, epochs=epochs, batch=batch, lr=.0001 if detect else .0003)
    state = torch.load(last, map_location="cpu", weights_only=True) if last.exists() else None
    if state and state["config"] != cfg:
        raise RuntimeError("断点参数或数据已变更，请更换 RUN 名称。")
    torch.manual_seed(args.seed)
    model = network(name, pretrained=state is None).cuda()
    optimizer = torch.optim.AdamW(model.parameters(), lr=cfg["lr"], weight_decay=.0001)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs)
    history = []
    if state:
        model.load_state_dict(state["model"])
        optimizer.load_state_dict(state["optimizer"])
        scheduler.load_state_dict(state["scheduler"])
        history = state["history"]
        del state
    best_score = max((row[metric] for row in history), default=-1.)

    def loader(split):
        dataset = Samples(root, data, split, detect)
        return DataLoader(dataset, batch_size=batch, shuffle=split == "train",
                          num_workers=args.workers, pin_memory=True,
                          persistent_workers=args.workers > 0 and split in ("train", "val"),
                          collate_fn=collate if detect else None)

    train, val = loader("train"), loader("val")
    if not detect:
        counts = torch.bincount(torch.tensor([o["category"]-1 for o in train.dataset.crops]),
                                minlength=len(NAMES))
        criterion = nn.CrossEntropyLoss(weight=counts.float().rsqrt().cuda())
    for epoch in range(len(history)+1, epochs+1):
        torch.manual_seed(args.seed + epoch)
        random.seed(args.seed + epoch)
        model.train()
        running = 0.
        for xs, ys in train:
            optimizer.zero_grad(set_to_none=True)
            if detect:
                targets = [{k: y[k].cuda(non_blocking=True) for k in ("boxes", "labels")} for y in ys]
                loss = sum(model(detector_input(xs), targets).values())
            else:
                with torch.autocast("cuda", dtype=torch.bfloat16):
                    loss = criterion(model(xs.cuda(non_blocking=True)), ys.cuda(non_blocking=True))
            if not torch.isfinite(loss):
                raise FloatingPointError(f"{name} epoch {epoch}: non-finite loss")
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 5., error_if_nonfinite=True)
            optimizer.step()
            running += loss.item()
        scheduler.step()
        result = evaluate(model, val, detect)
        row = {"epoch": epoch, "loss": running/len(train), **result}
        history.append(row)
        print(name, epoch, "/", epochs, "loss", round(row["loss"], 4),
              "val", metric, round(result[metric], 4), flush=True)
        weights = {"config": cfg, "model": model.state_dict(), "epoch": epoch}
        if result[metric] > best_score:
            best_score = result[metric]
            save(best, weights)
        save(last, dict(weights, optimizer=optimizer.state_dict(),
                        scheduler=scheduler.state_dict(), history=history))
        (folder / "validation.json").write_text(json.dumps(history, indent=2), encoding="utf-8")
    if args.evaluate_test:
        checkpoint = torch.load(best, map_location="cpu", weights_only=True)
        model.load_state_dict(checkpoint["model"])
        scores = {"best_epoch": checkpoint["epoch"], "test": evaluate(model, loader("test"), detect)}
        if detect:
            scores["negative_check"] = evaluate(model, loader("negative_check"), True)
        (folder / "test.json").write_text(json.dumps(scores, indent=2), encoding="utf-8")
        print(name, "test", metric, scores["test"][metric], flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--start-training", action="store_true")
    p.add_argument("--evaluate-test", action="store_true")
    p.add_argument("--include-pmid", action="store_true")
    p.add_argument("--include-emds", action="store_true")
    p.add_argument("--drive", type=Path, default=Path("/content/drive/MyDrive/AquaScope"))
    p.add_argument("--work", type=Path, default=Path("/content/aquascope-train"))
    p.add_argument("--run", default="baseline-01")
    p.add_argument("--models", nargs="+", choices=MODELS, default=MODELS)
    for name, default in [("epochs", 20), ("det-epochs", 15), ("batch", 128),
                          ("det-batch", 4), ("workers", 2), ("seed", 42)]:
        p.add_argument("--"+name, type=int, default=default)
    args = p.parse_args()
    if not args.start_training:
        print("未启用训练。")
        return
    if args.include_emds and not args.include_pmid:
        p.error("The EMDS-7 extension requires the PMID2019 class offset.")
    if not torch.cuda.is_available() or "A100" not in torch.cuda.get_device_name(0):
        p.error("请在 Colab 选择 A100。当前未开始训练。")
    if min(args.epochs, args.det_epochs, args.batch, args.det_batch) < 1 or args.workers < 0:
        p.error("Invalid epoch, batch or worker count")
    if not args.run or Path(args.run).name != args.run or args.run in (".", ".."):
        p.error("Use a single run folder name")
    print(torch.cuda.get_device_name(0), torch.__version__, torchvision.__version__, flush=True)
    torch.backends.cuda.matmul.allow_tf32 = True
    torch.backends.cudnn.allow_tf32 = True
    fingerprint = stage(args.drive / "data", args.work)
    data = json.loads((args.work / "index.json").read_text(encoding="utf-8"))["images"]
    NAMES[:] = FRESH_NAMES
    if args.include_pmid:
        extra, labels, signature = stage_marine(args.drive / "data", args.work)
        data.extend(extra)
        NAMES.extend("PMID2019/" + label for label in labels)
        fingerprint += "+" + signature
        print("PMID2019 added to train only. Validation/test remain FMPD only.")
    if args.include_emds:
        from emds_pack import stage_emds
        extra, labels, signature = stage_emds(args.drive / "data", args.work, len(NAMES))
        data.extend(extra)
        NAMES.extend("EMDS-7/" + label for label in labels)
        fingerprint += "+" + signature
        if (len({im['id'] for im in data}) != len(data) or
                len({o['id'] for im in data for o in im['objects']}) != sum(len(im['objects']) for im in data)):
            raise ValueError("Duplicate image or object ID in combined dataset")
        print("EMDS-7 added to train only. Unknown annotations are excluded from targets.")
    print("Train images:", sum(i["split"] == "train" for i in data), "classes:", len(NAMES))
    config = {"dataset": fingerprint, "classes": NAMES, "seed": args.seed,
              "torch": str(torch.__version__), "torchvision": str(torchvision.__version__)}
    for name in args.models:
        fit(name, data, args.work, config, args)
        torch.cuda.empty_cache()


if __name__ == "__main__":
    main()
