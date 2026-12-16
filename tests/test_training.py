"""Offline preparation, notebook and metric checks. No torch or training required."""
import csv
import io
import json
import sys
import tempfile
import unittest
import zipfile
from collections import Counter
from contextlib import redirect_stdout
from pathlib import Path

from PIL import Image

TRAINING = Path(__file__).resolve().parents[1] / "training"
sys.path.insert(0, str(TRAINING))
import fmpd
from pmid_pack import read_voc, source_splits, stage_marine
from emds_audit import audit, inspect_xml
from emds_pack import select, objects_for
from metrics import classification, detection


class PreparationTests(unittest.TestCase):
    def setUp(self):
        self.rows = [{"image_id": "1", "split": "train", "file_name": "sample.tif",
                      "zip_path": "sample.tif", "source_fold": "1",
                      "phytoplankton_boxes": "1", "non_phytoplankton_boxes": "1"}]
        self.coco = {
            "images": [{"id": 1, "file_name": "sample.tif", "width": 16, "height": 8}],
            "categories": [{"id": i, "name": c} for i, c in enumerate(fmpd.NAMES, 1)],
            "annotations": [
                {"id": 1, "image_id": 1, "bbox": [0, 0, 4, 4], "category_id": 3},
                {"id": 2, "image_id": 1, "bbox": [6, 3, 10, 5], "category_id": 2}]}

    def test_project_partitions(self):
        with fmpd.MANIFEST.open(encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len({r["file_name"] for r in rows}), 293)
        self.assertEqual(Counter(r["split"] for r in rows), fmpd.SPLITS)
        self.assertEqual(sum(int(r["phytoplankton_boxes"]) for r in rows), 1439)
        self.assertEqual(sum(int(r["non_phytoplankton_boxes"]) for r in rows), 1723)

    def test_split_and_box_guards(self):
        self.rows[0]["split"] = "test"
        with self.assertRaises(ValueError):
            fmpd.make_index(self.coco, self.rows)
        self.rows[0]["split"] = "train"
        self.coco["annotations"][1]["bbox"][2] += 1
        with self.assertRaises(ValueError):
            fmpd.make_index(self.coco, self.rows)

    def test_archive_roundtrip(self):
        index = fmpd.make_index(self.coco, self.rows)
        self.assertEqual(index[0]["objects"][1]["box"], [6, 3, 16, 8])
        image = io.BytesIO()
        Image.new("RGB", (16, 8), "blue").save(image, "TIFF")
        archive = io.BytesIO()
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            root = Path(tmp)
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("sample.tif", image.getvalue())
                z.writestr("dataset/annotations.json", json.dumps(self.coco))
                fmpd.write_pack(z, root / fmpd.PACK, self.rows, index)
            report = {"sha256": fmpd.digest(root / fmpd.PACK), "splits": fmpd.summary(index)}
            fmpd.publish(root, root / "drive", report)
            fmpd.stage(root / "drive", root / "vm")
            with Image.open(root / "vm/crops/2.png") as crop:
                self.assertEqual(crop.size, (224, 224))
            self.assertEqual((root / "vm/images/1.tif").read_bytes(), image.getvalue())
            (root / "drive" / fmpd.PACK).write_bytes(b"broken")
            with self.assertRaises(IOError):
                fmpd.stage(root / "drive", root / "vm2")

    def test_notebooks(self):
        for path in TRAINING.glob("*.ipynb"):
            cells = json.loads(path.read_text(encoding="utf-8"))["cells"]
            code = ["".join(c["source"]) for c in cells if c["cell_type"] == "code"]
            for cell in code:
                compile(cell, path.name, "exec")
            if path.name.startswith("07_"):
                self.assertIn((TRAINING / 'train_joint.py').read_text(encoding='utf8'),code[1])
                self.assertIn("runtime.unassign",code[-1])
                env={}
                with redirect_stdout(io.StringIO()):
                    exec(code[0],env)
                    exec(code[-1],env)
                self.assertFalse(env["START_TRAINING"])
                self.assertNotIn("summary",env)
                continue
            if path.name.startswith("06_"):
                self.assertIn("emds_audit", "".join(code))
                self.assertNotIn("start-training", "".join(code))
                self.assertNotIn("from fmpd", "".join(code))
                self.assertIn("result['at_least'][k]", code[-1])
                continue
            if path.name.startswith("03_"):
                self.assertIn("parse_xml", code[0])
                self.assertNotIn("start-training", "".join(code))
                self.assertNotIn("JPEGImages", "".join(code))
                continue
            if path.name.startswith("04_"):
                self.assertIn("cache_inputs", "".join(code))
                self.assertNotIn("start-training", "".join(code))
            elif path.name.startswith("01"):
                self.assertNotIn("train.py", "".join(code))
                self.assertIn(fmpd.MANIFEST.read_text(encoding="utf-8-sig"), code[1])
            else:
                env = {}
                with redirect_stdout(io.StringIO()):
                    exec(code[0], env)
                    self.assertFalse(env["START_TRAINING"])
                    self.assertFalse(env["EVALUATE_TEST"])
                    exec(code[-1], env)
                self.assertNotIn("job", env)
                self.assertEqual("--include-pmid" in code[-1], path.name.startswith("05_"))
                self.assertEqual("--include-emds" in code[-1], path.name.startswith("05_"))
                if path.name.startswith("05_"):
                    self.assertIn((TRAINING / "emds_pack.py").read_text(encoding="utf8"), "".join(code))
                for name in ("metrics.py", "train.py"):
                    self.assertIn((TRAINING / name).read_text(encoding="utf-8"), "".join(code))
            self.assertIn((TRAINING / "fmpd.py").read_text(encoding="utf-8"), "".join(code))

    def test_emds_filename_difference(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            rows = [(f'{i}.png',int(i<877),3+int(i<488)) for i in range(990)]
            cut = [(f'priority-{i}.png',0,2) for i in range(62)]
            for name, records in [('review_multibox',cut+rows),('priority_multiclass',cut)]:
                with (folder/(name+'.csv')).open('w',newline='') as f:
                    writer = csv.writer(f)
                    writer.writerow(['file','unknown_raw','candidates'])
                    writer.writerows(records)
            self.assertEqual([r['file'] for r in select(folder)],[r[0] for r in rows])
            with (folder/'priority_multiclass.csv').open('a') as f:
                f.write('extra.png,0,2\n')
            with self.assertRaises(ValueError):
                select(folder)

    def test_emds_legacy_prefix(self):
        xml = b'<annotation><filename>EMDS6-G003-012-1.png</filename><size><width>10</width><height>8</height></size></annotation>'
        good = inspect_xml(xml, 'EMDS7-G003-012-1.png', (10,8))
        self.assertTrue(good['legacy_prefix_only'])
        self.assertEqual(good['issues'], {})
        for name in ['EMDS7-G004-012-1.png', 'EMDS7-G003-013-1.png', 'EMDS8-G003-012-1.png']:
            self.assertEqual(inspect_xml(xml, name, (10,8))['issues'], {'filename_mismatch':1})

    def test_emds_audit(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            folder = Path(tmp)
            archive = folder/'test.zip'
            image = io.BytesIO()
            Image.new('RGB', (100, 100), 'gray').save(image,'PNG')
            objects = ''.join(f'<object><name>{name}</name><bndbox><xmin>{x}</xmin>'
                              f'<ymin>1</ymin><xmax>{x+4}</xmax><ymax>4</ymax></bndbox></object>'
                              for name,x in [('unknown',2),('G012',10),('G003',20),('G022',30)])
            with zipfile.ZipFile(archive,'w') as z:
                z.writestr('img/a.png',image.getvalue())
                z.writestr('xml/a.xml','<annotation><filename>a.png</filename><size><width>100</width>'
                           '<height>100</height></size>'+objects+'</annotation>')
            report = audit(archive,folder/'reports')
            with (folder/'reports/fields.csv').open(encoding='utf-8-sig') as f:
                row = next(csv.DictReader(f))
            with zipfile.ZipFile(archive) as z:
                objects = objects_for(z.read('xml/a.xml'),row)
            self.assertEqual([o['label'] for o in objects],['G003','G022'])
            self.assertEqual(objects[0]['box'],[19,0,24,4])
            self.assertEqual(report['raw'],4)
            self.assertEqual(report['unknown'],1)
            self.assertEqual(report['multi_with_unknown'],1)
            self.assertEqual(report['multi_clean_no_unknown'],0)
            self.assertEqual(report['priority_no_unknown'],0)
            self.assertEqual(report['valid_candidates'],2)
            self.assertEqual(report['two_small_multiclass'],1)
            self.assertEqual(report['priority'],1)


class MetricTests(unittest.TestCase):
    def test_marine_labels_are_not_validation_targets(self):
        matrix = [[int(i == j and i < 5) for i in range(6)] for j in range(6)]
        names = fmpd.NAMES + ["PMID2019/test"]
        self.assertEqual(classification(matrix, names)["macro_f1"], 1.)
        matrix[2][2], matrix[2][5] = 0, 1
        self.assertEqual(classification(matrix, names)["macro_f1"], .8)
        self.assertEqual(classification(matrix, names)["accuracy"], .8)

    def test_marine_index_guards(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            source = path / "ImageSets/Main"
            source.mkdir(parents=True)
            for name, value in [("train", "2"), ("val", "1"), ("test", "3")]:
                (source/(name+".txt")).write_text(value)
            self.assertEqual(source_splits(path)["3"], "test")
            (source/"val.txt").write_text("2")
            with self.assertRaises(ValueError):
                source_splits(path)
            pack=path/"pmid1770-v1.zip"
            with zipfile.ZipFile(pack, "w") as z:
                z.writestr("marine.json",json.dumps({"classes":["A"],"images":[{"split":"test"}]*1770}))
            (path/"pmid1770.json").write_text(json.dumps({"classes":["A"],"sha256":fmpd.digest(pack)}))
            with self.assertRaises((ValueError,KeyError)):
                stage_marine(path,path)

    def test_voc_bounds(self):
        xml = b"""<annotation><filename>10.jpg</filename><size><width>30</width>
        <height>20</height></size><object><name> Species A </name><Difficult>0</Difficult>
        <bndbox><xmin>1</xmin><ymin>1</ymin><xmax>30</xmax><ymax>20</ymax></bndbox>
        </object></annotation>"""
        self.assertEqual(read_voc(xml,"10.jpg"),(30,20,[{"label":"species a","box":[0,0,30,20]}]))
        with self.assertRaises(ValueError):
            read_voc(xml, "12.jpg")
        with self.assertRaises(ValueError):
            read_voc(xml.replace(b"20</ymax>", b"21</ymax>"),"10.jpg")

    def test_classification(self):
        self.assertEqual(classification([[int(i == j) for i in range(5)]
                                         for j in range(5)])["macro_f1"], 1.)

    def test_match_once_and_check_distractors(self):
        positive, noise = [0, 0, 3, 3], [7, 7, 10, 10]
        im = {"file_name": "one", "objects": [{"category": 3, "box": positive},
                                               {"category": 2, "box": noise}]}
        scores = detection([(im, [(.9, positive), (.8, positive), (.7, noise)])])
        self.assertEqual(scores["ap50"], 1.)
        self.assertEqual(scores["false_positives"], 2)
        self.assertEqual(scores["count_mae"], 2)
        self.assertEqual(scores["distractor_fp"], 1)
        im["objects"].pop(0)
        scores = detection([(im, [(.7, noise)])])
        self.assertIsNone(scores["ap50"])
        self.assertEqual(scores["count_mae"], 1)
