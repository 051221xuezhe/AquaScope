import io
import unittest
from importlib.util import find_spec
from unittest.mock import Mock, patch

import httpx
from PIL import Image

from backend.main import app


class UploadTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        )
        self.addAsyncCleanup(self.client.aclose)

    async def upload(self, content):
        return await self.client.post(
            "/api/predict", files={"file": ("frame", content)}
        )

    async def test_decode_and_unavailable(self):
        self.assertEqual((await self.upload(b"broken")).status_code, 400)
        for fmt, code in (("GIF", 415), ("PNG", 503)):
            buf = io.BytesIO()
            Image.new("RGB", (100, 100)).save(buf, fmt)
            with patch.object(app.state, "model", None):
                self.assertEqual((await self.upload(buf.getvalue())).status_code, code)

    async def test_orientation_before_inference(self):
        buf = io.BytesIO()
        exif = Image.Exif()
        exif[274] = 6
        Image.new("L", (60, 120)).save(buf, "JPEG", exif=exif)
        model = Mock(device="cpu")
        model.predict.return_value = {
            "boxes": [],
            "target_count": 0,
            "non_target_count": 0,
        }
        with patch.object(app.state, "model", model):
            self.assertTrue(
                (await self.client.get("/api/health")).json()["model_loaded"]
            )
            response = await self.upload(buf.getvalue())
        self.assertEqual(response.status_code, 200)
        (image,) = model.predict.call_args.args
        self.assertEqual((image.size, image.mode), ((120, 60), "RGB"))


@unittest.skipUnless(
    find_spec("torch") and find_spec("torchvision"), "Requires PyTorch"
)
class RoutingTests(unittest.TestCase):
    def test_one_percent_and_duplicates(self):
        import torch
        from backend import cascade
        from backend.cascade import Cascade

        det = Mock()
        det.parameters.return_value = iter([torch.empty(1)])
        # Two overlapping small boxes, two at exactly 1%, debris and a low score.
        det.return_value = [
            dict(
                boxes=torch.tensor(
                    [
                        [0.0, 0.0, 9.0, 10.0],
                        [0.0, 0.0, 9.0, 10.0],
                        [0.0, 0.0, 10.0, 10.0],
                        [0.0, 0.0, 10.0, 10.0],
                        [50.0, 50.0, 70.0, 70.0],
                        [0.0, 0.0, 4.0, 4.0],
                    ]
                ),
                scores=torch.tensor([0.99, 0.98, 0.95, 0.90, 0.75, 0.74]),
                labels=torch.tensor([1, 1, 1, 1, 2, 1]),
            )
        ]
        model = Cascade.__new__(Cascade)
        model.pipe = det, "joint-11", 0.28, "joint-13", -0.25
        with patch.object(
            cascade,
            "evidence",
            side_effect=lambda net, x, scores: -torch.ones_like(scores),
        ) as ev:
            data = model.predict(Image.new("RGB", (100, 100)))
        self.assertEqual(
            [(c.args[0], len(c.args[1])) for c in ev.call_args_list],
            [("joint-13", 2), ("joint-11", 2)],
        )
        self.assertEqual(
            [b["verifier"] for b in data["boxes"]],
            ["joint-13", "joint-11", "joint-11", None],
        )
        self.assertEqual((data["target_count"], data["non_target_count"]), (3, 1))
        self.assertEqual(data["duplicate_boxes"], [[0.0, 0.0, 9.0, 10.0]])
