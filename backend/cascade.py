"""Offline P2 detection and size-routed debris verification. No training imports."""

import argparse
import hashlib
import json
from pathlib import Path

import torch
from PIL import Image, ImageDraw, ImageOps
from torchvision.models import resnet18
from torchvision.models.detection import fasterrcnn_resnet50_fpn
from torchvision.models.detection.anchor_utils import AnchorGenerator
from torchvision.ops import FrozenBatchNorm2d, box_iou, roi_align
from torchvision.transforms.functional import pil_to_tensor

ROOT = Path(__file__).resolve().parents[1]
ANCHORS = (24, 48, 96, 192, 384)
CUT = 0.75
SIDE = 160
DETECTOR = "joint-07-p2/fasterrcnn_resnet50_fpn_p2/candidate.pt"
LARGE = "joint-11-mined/resnet18_debris/verifier.pt"
SMALL = "joint-13-bloom/resnet18_debris/verifier.pt"


def freeze(module):
    # Offline TorchVision construction defaults to ordinary BatchNorm.
    for key, child in module.named_children():
        if isinstance(child, torch.nn.BatchNorm2d):
            setattr(module, key, FrozenBatchNorm2d(child.num_features, eps=0.0))
        else:
            freeze(child)


def load(runs, device):
    manifest = json.loads(
        (ROOT / "models/routed-parts/manifest.json").read_text(encoding="utf8")
    )

    def checkpoint(name):
        with (runs / name).open("rb") as stream:
            if (
                hashlib.file_digest(stream, "sha256").hexdigest()
                != manifest[name]["sha256"]
            ):
                raise ValueError(f"Unexpected checkpoint: {name}")
            stream.seek(0)
            return torch.load(stream, map_location="cpu", weights_only=True)

    def verifier(name):
        state = checkpoint(name)
        if state["detector"] != manifest[DETECTOR]["sha256"] or state["side"] != SIDE:
            raise ValueError(f"Incompatible verifier: {name}")
        net = resnet18(weights=None, num_classes=2)
        net.load_state_dict(state["model"])
        return net.eval().to(device), state["cut"]

    state = checkpoint(DETECTOR)
    if (
        tuple(state["anchors"]) != ANCHORS
        or state["threshold"] != CUT
        or state["min_size"] != 800
    ):
        raise ValueError("Unexpected P2 configuration")
    anchors = AnchorGenerator(tuple((x,) for x in ANCHORS), ((0.5, 1.0, 2.0),) * 5)
    detector = fasterrcnn_resnet50_fpn(
        weights=None,
        weights_backbone=None,
        num_classes=3,
        rpn_anchor_generator=anchors,
        min_size=800,
        max_size=1200,
        rpn_pre_nms_top_n_test=1000,
        rpn_post_nms_top_n_test=400,
        box_score_thresh=0.05,
        box_detections_per_img=100,
    )
    freeze(detector.backbone)
    detector.load_state_dict(state["model"])
    return detector.eval().to(device), *verifier(LARGE), *verifier(SMALL)


def crop(image, boxes):
    """Use the detector input RGB uint8 image and its unscaled xyxy coordinates."""
    if len(boxes) == 0:
        return torch.empty((0, 3, SIDE, SIDE), device=image.device, dtype=torch.uint8)
    boxes = boxes.to(device=image.device, dtype=torch.float32)
    pad = (boxes[:, 2:] - boxes[:, :2]) * 0.08
    region = torch.cat((boxes[:, :2] - pad, boxes[:, 2:] + pad), 1)
    region[:, 0::2].clamp_(0, image.shape[-1])
    region[:, 1::2].clamp_(0, image.shape[-2])
    patches = roi_align(
        image[None].float(), [region], (SIDE, SIDE), sampling_ratio=1, aligned=True
    )
    return patches.round().clamp_(0, 255).byte()


def inputs(x):
    v = x.float() / 255
    mean = v.new_tensor([0.485, 0.456, 0.406]).view(1, 3, 1, 1)
    std = v.new_tensor([0.229, 0.224, 0.225]).view(1, 3, 1, 1)
    return ((v - mean) / std).contiguous(memory_format=torch.channels_last)


@torch.no_grad()
def evidence(net, x, p2scores):
    """Require consistent debris scores across flips. Strong P2 targets need more evidence."""
    net.eval()
    logits = []
    for chunk in x.split(256):
        if not len(chunk):
            continue
        v = inputs(chunk)
        preds = net(torch.cat([v, v.flip(2), v.flip(3), v.flip((2, 3))]))
        logits.append((preds[:, 1] - preds[:, 0]).view(4, -1).amin(0).cpu())
    if not logits:
        return torch.empty(0)
    return torch.cat(logits) - 0.65 * torch.logit(p2scores.cpu().clamp(0.5, 0.99999))


def suppress(boxes, keep):
    # Ordered by descending P2 score. Do not suppress a cell just because it lies in a colony.
    if len(boxes) < 2:
        return keep
    overlap = box_iou(boxes, boxes)
    wh = boxes[:, 2:] - boxes[:, :2]
    area = wh.prod(1)
    ratio = area[:, None] / area[None, :]
    centers = boxes[:, :2] + wh / 2
    dist = (
        (centers[:, None] - centers[None, :]).abs() / wh[:, None].clamp_min(1)
    ).amax(2)
    conflict = (overlap >= 0.44) & (ratio > 0.46) & (ratio < 2.18) & (dist < 0.32)
    out = keep.clone()
    for j in range(1, len(boxes)):
        if out[j] and (conflict[:j, j] & out[:j]).any():
            out[j] = False
    return out


def small(im, boxes):
    return (boxes[:, 2:] - boxes[:, :2]).prod(1) < 0.01 * im.shape[-1] * im.shape[-2]


def route(boxes, tiny, accepted):
    out = accepted.clone()
    out[tiny] = suppress(boxes[tiny], accepted[tiny])
    return out


@torch.inference_mode()
def predict(pipe, rgb):
    det, old, cut, new, t = pipe
    im = rgb.to(next(det.parameters()).device)
    p = det([im.float() / 255])[0]
    mask = (p["labels"] == 1) & (p["scores"] >= CUT)
    boxes = p["boxes"][mask].cpu()
    scores = p["scores"][mask].cpu()
    tiny = small(im, boxes)
    accepted = torch.zeros_like(tiny)
    for flag, net, thresh in ((tiny, new, t), (~tiny, old, cut)):
        if flag.any():
            accepted[flag] = evidence(net, crop(im, boxes[flag]), scores[flag]) < thresh
    keep = route(boxes, tiny, accepted)
    debris = (p["labels"] == 2) & (p["scores"] >= CUT)
    return {
        "boxes": boxes[keep],
        "scores": scores[keep],
        "small_mask": tiny[keep],
        "non_target_boxes": p["boxes"][debris].cpu(),
        "non_target_scores": p["scores"][debris].cpu(),
        "rejected_boxes": boxes[~accepted],
        "duplicate_boxes": boxes[accepted & ~keep],
    }


class Cascade:
    def __init__(self, runs=ROOT / "models"):
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.pipe = load(Path(runs), self.device)

    def predict(self, image):
        result = predict(self.pipe, pil_to_tensor(image.convert("RGB")))
        boxes = []
        for label, prefix in (("target", ""), ("non-target", "non_target_")):
            coords = result[prefix + "boxes"].tolist()
            scores = result[prefix + "scores"].tolist()
            for i, (xyxy, score) in enumerate(zip(coords, scores, strict=True)):
                verifier = None
                if label == "target":
                    verifier = "joint-13" if result["small_mask"][i] else "joint-11"
                boxes.append(
                    {
                        "id": len(boxes) + 1,
                        "xyxy": xyxy,
                        "label": label,
                        "score": score,
                        "verifier": verifier,
                        "class_name": None,
                        "class_score": None,
                    }
                )
        return {
            "width": image.width,
            "height": image.height,
            "threshold": CUT,
            "boxes": boxes,
            "target_count": len(result["boxes"]),
            "non_target_count": len(result["non_target_boxes"]),
            "rejected_boxes": result["rejected_boxes"].tolist(),
            "duplicate_boxes": result["duplicate_boxes"].tolist(),
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("images", nargs="+", type=Path)
    parser.add_argument("--output", type=Path, default=Path("experiments/local-routed"))
    args = parser.parse_args()
    model = Cascade()
    args.output.mkdir(parents=True, exist_ok=True)
    for path in args.images:
        with Image.open(path) as src:
            image = ImageOps.exif_transpose(src).convert("RGB")
        data = model.predict(image)
        draw = ImageDraw.Draw(image)
        for item in data["boxes"]:
            draw.rectangle(
                item["xyxy"],
                outline="#08dc77" if item["label"] == "target" else "#409aff",
                width=2,
            )
        for key, color in (
            ("rejected_boxes", "#ff8020"),
            ("duplicate_boxes", "#9942ff"),
        ):
            for box in data[key]:
                draw.rectangle(box, outline=color, width=2)
        image.save(args.output / (path.name + ".review.png"))
        (args.output / (path.name + ".json")).write_text(
            json.dumps(data, indent=2), encoding="utf8"
        )
        print(path, data["target_count"], "targets", model.device)


if __name__ == "__main__":
    main()
