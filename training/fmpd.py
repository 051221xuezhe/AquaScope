"""Prepare and stage the official FMPD v1 dataset. No training or model imports."""
import csv
import hashlib
import io
import json
import shutil
import subprocess
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

from PIL import Image, ImageOps

URL = "https://zenodo.org/records/11126643/files/FMPD.zip?download=1"
MD5 = "14afb8193d3bd8957abb4e5fa41370c7"
NAMES = ["Other-phytoplankton", "Non-phytoplankton", "Woronichinia", "Spiroides", "Dinobryon"]
NON_TARGET = 2
SPLITS = {"train": 171, "val": 57, "test": 57, "negative_check": 8}
PACK = "fmpd-v1.zip"
MANIFEST = Path(__file__).resolve().parents[1] / "data/manifests/FMPD-image-split.csv"


def digest(path, algo="sha256"):
    h = hashlib.new(algo)
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(4 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download(work):
    raw = work / "FMPD.zip"
    if raw.exists() and digest(raw, "md5") == MD5:
        return raw
    part = raw.with_suffix(".zip.part")
    subprocess.run(["curl", "-fL", "--connect-timeout", "30", "--retry", "5",
                    "--speed-limit", "1000", "--speed-time", "90", "-C", "-",
                    "-o", str(part), URL], check=True)
    if digest(part, "md5") != MD5:
        part.replace(work / "FMPD.invalid")
        raise ValueError("FMPD.zip MD5 不符，已隔离。请重新运行准备步骤。")
    part.replace(raw)
    return raw


def make_index(coco, rows):
    """Validate image identities, assigned folds, labels and xywh boxes before cropping."""
    if {c["id"]: c["name"] for c in coco["categories"]} != dict(enumerate(NAMES, 1)):
        raise ValueError("Unexpected categories")
    images = {im["id"]: im for im in coco["images"]}
    if len(images) != len(rows) or len(images) != len(coco["images"]):
        raise ValueError("Inconsistent image list")
    groups = defaultdict(list)
    seen = set()
    for a in coco["annotations"]:
        cid, aid, iid = a["category_id"], a["id"], a["image_id"]
        if aid in seen or iid not in images or cid not in range(1, 6) or a.get("iscrowd"):
            raise ValueError(f"Invalid annotation {aid}")
        seen.add(aid)
        im = images[iid]
        x, y, w, h = a["bbox"]
        if not (0 <= x < x+w <= im["width"] and 0 <= y < y+h <= im["height"]):
            raise ValueError(f"Invalid bbox {aid}")
        groups[iid].append({"id": aid, "category": cid, "box": [x, y, x+w, y+h]})

    result, filenames, ids = [], set(), set()
    for r in rows:
        iid, split, name = int(r["image_id"]), r["split"], r["file_name"]
        im = images[iid]
        if iid in ids or name in filenames or name != im["file_name"]:
            raise ValueError(f"Duplicate or mismatched image {iid}")
        ids.add(iid)
        filenames.add(name)
        fold = r["source_fold"]
        expected = {"1": "train", "2": "train", "3": "train", "4": "val",
                    "5": "test", "": "negative_check"}[fold]
        objects = groups[iid]
        n = sum(a["category"] == NON_TARGET for a in objects)
        positives = len(objects) - n
        if (split != expected or (positives == 0) != (split == "negative_check")
                or positives != int(r["phytoplankton_boxes"])
                or n != int(r["non_phytoplankton_boxes"])):
            raise ValueError(f"Split or count mismatch for {name}")
        result.append({**im, "split": split, "objects": objects})
    return result


def summary(index):
    stats = {}
    for split in SPLITS:
        subset = [im for im in index if im["split"] == split]
        counts = Counter(obj["category"] for im in subset for obj in im["objects"])
        stats[split] = {"images": len(subset), "targets": sum(counts.values())-counts[2],
                        "non_target": counts[2], "by_class": dict(zip(NAMES, (counts[i] for i in range(1, 6))))}
    return stats


def write_pack(source, dest, rows, index):
    pixels = {}
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as out:
        for i, (row, im) in enumerate(zip(rows, index), 1):
            raw = source.read(row["zip_path"])
            with Image.open(io.BytesIO(raw)) as original:
                if original.size != (im["width"], im["height"]):
                    raise ValueError(im["file_name"])
                image = original.convert("RGB")
            key = hashlib.sha256(image.tobytes()).digest()
            if key in pixels:
                raise ValueError(f"Duplicate pixels: {pixels[key]} and {im['file_name']}")
            pixels[key] = im["file_name"]
            out.writestr(f"images/{im['id']}.tif", raw)
            for obj in im["objects"]:
                crop = image.crop(obj["box"])
                # Keep aspect ratio. Square padding prevents distortion of long organisms.
                crop = ImageOps.pad(crop, (224, 224), method=Image.Resampling.BILINEAR,
                                    color=(124, 116, 104))
                buffer = io.BytesIO()
                crop.save(buffer, "PNG", compress_level=1)
                out.writestr(f"crops/{obj['id']}.png", buffer.getvalue(), zipfile.ZIP_STORED)
            if i % 25 == 0 or i == len(rows):
                print(f"已核对并打包 {i}/{len(rows)} 张", flush=True)
        out.writestr("index.json", json.dumps({"classes": NAMES, "images": index}))
        out.writestr("annotations.json", source.read("dataset/annotations.json"))


def prepare(work, manifest=MANIFEST):
    work.mkdir(parents=True, exist_ok=True)
    raw = download(work)
    with zipfile.ZipFile(raw) as source, manifest.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
        index = make_index(json.loads(source.read("dataset/annotations.json")), rows)
        if Counter(im["split"] for im in index) != SPLITS or sum(len(i["objects"]) for i in index) != 3162:
            raise ValueError("Unexpected FMPD v1 split sizes")
        tmp = work / (PACK + ".part")
        write_pack(source, tmp, rows, index)
    with zipfile.ZipFile(tmp) as z:
        if z.testzip() is not None:
            raise IOError("Archive CRC verification failed")
    tmp.replace(work / PACK)
    return {"source": URL, "md5": MD5, "sha256": digest(work / PACK),
            "bytes": (work / PACK).stat().st_size, "splits": summary(index)}


def publish(work, drive, report):
    drive.mkdir(parents=True, exist_ok=True)
    dest = drive / PACK
    if not dest.exists() or digest(dest) != report["sha256"]:
        tmp = drive / (PACK + ".part")
        shutil.copyfile(work / PACK, tmp)
        if digest(tmp) != report["sha256"]:
            raise IOError("Drive 文件校验失败，请重试保存步骤。")
        tmp.replace(dest)
    (drive / "summary.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("Drive 数据包已校验", dest)


def stage(drive, work):
    """Copy once from Drive and unpack to the Colab VM, never train over Drive FUSE."""
    report = json.loads((drive / "summary.json").read_text(encoding="utf-8"))
    work.mkdir(parents=True, exist_ok=True)
    pack = work / PACK
    if not pack.exists() or digest(pack) != report["sha256"]:
        shutil.copyfile(drive / PACK, pack)
        if digest(pack) != report["sha256"]:
            raise IOError("数据包 SHA-256 不符，请重新检查 Drive 文件。")
    with zipfile.ZipFile(pack) as z:
        for item in z.infolist():
            path = Path(item.filename)
            if path.is_absolute() or ".." in path.parts or path.drive:
                raise ValueError(item.filename)
            z.extract(item, work)
    index = json.loads((work / "index.json").read_text(encoding="utf-8"))
    if index["classes"] != NAMES or summary(index["images"]) != report["splits"]:
        raise ValueError("Dataset metadata mismatch")
    print("已就绪", report["splits"])
    return report["sha256"]
