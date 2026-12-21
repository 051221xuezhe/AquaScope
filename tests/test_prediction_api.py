"""CPU-only API tests. No model files, torch or network required."""
import io
import json
import os
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import Mock, patch

import httpx
from PIL import Image

from backend.prediction import InferenceResult
from backend.schemas import ErrorResponse, Prediction
from backend.service import LOG, ROOT, create_app, settings

EXAMPLES = ROOT / "docs/api/examples"
TARGET = dict(xyxy=[0, 24, 100, 125], label="target", score=0.91,
              class_name="示例类别 A", class_score=0.84)
OTHER = dict(xyxy=[510, 380, 640, 480], label="non-target", score=0.78)


def sample(name):
    return json.loads((EXAMPLES / f"predict-{name}.json").read_text(encoding="utf-8"))


def upload(fmt="PNG", size=(640, 480), **options):
    data = io.BytesIO()
    with Image.new("RGB", size, "white") as image:
        image.save(data, fmt, **options)
    return ("image.bin", data.getvalue(), "application/octet-stream")


@asynccontextmanager
async def client(loader=None, **options):
    app = create_app(loader, **options)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url="http://test") as session:
            yield session


async def request(session, file=None):
    return await session.post("/api/predict", files={"file": file or upload()})


class PredictionTests(unittest.IsolatedAsyncioTestCase):
    async def test_examples_and_single_initialization(self):
        predictor = Mock(side_effect=[InferenceResult(detections=[TARGET, OTHER]),
                                      InferenceResult(detections=[])])
        loader = Mock(return_value=predictor)
        async with client(loader, model_dir=Path("test-models")) as session:
            self.assertTrue((await session.get("/api/health")).json()["model_loaded"])
            for name in ("success", "empty"):
                response = await request(session)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json(), sample(name))
                Prediction.model_validate(sample(name))
        loader.assert_called_once_with(Path("test-models"))
        self.assertEqual(predictor.call_count, 2)

    async def test_threshold_uses_detection_score(self):
        result = InferenceResult(detections=[
            dict(TARGET, score=0.49, class_score=1),
            dict(TARGET, score=0.50, class_score=0.02), OTHER,
        ])
        async with client(lambda _: lambda image: result) as session:
            data = (await request(session)).json()
        self.assertEqual([b["score"] for b in data["boxes"]], [0.50, 0.78])
        self.assertEqual([b["id"] for b in data["boxes"]], [1, 2])
        self.assertEqual((data["target_count"], data["non_target_count"]), (1, 1))

    async def test_only_non_targets(self):
        async with client(lambda _: lambda image: InferenceResult(detections=[OTHER])) as session:
            data = (await request(session)).json()
        self.assertEqual((data["target_count"], data["non_target_count"]), (0, 1))
        self.assertIsNone(data["boxes"][0]["class_score"])
        self.assertIsNone(data["boxes"][0]["class_name"])

    async def test_exif_and_original_coordinates(self):
        exif = Image.Exif()
        exif[274] = 6
        sizes = []

        def rotated(image):
            sizes.append(image.size)
            return InferenceResult(detections=[dict(TARGET, xyxy=[10, 25, 170, 180])],
                                   scale_x=0.5, scale_y=0.25, pad_left=10, pad_top=20)

        async with client(lambda _: rotated) as session:
            response = await request(session, upload("JPEG", (640, 320), exif=exif))
        data = response.json()
        self.assertEqual(sizes, [(320, 640)])
        self.assertEqual((data["width"], data["height"]), (320, 640))
        self.assertEqual(data["boxes"][0]["xyxy"], [0, 20, 320, 640])

    async def test_static_formats_detected_from_content(self):
        async with client(lambda _: lambda image: InferenceResult(detections=[])) as session:
            for fmt in ("PNG", "JPEG", "WEBP", "BMP"):
                with self.subTest(fmt=fmt):
                    result = await request(session, upload(fmt, (32, 24)))
                    self.assertEqual(result.status_code, 200)

    async def test_invalid_files_do_not_reach_predictor(self):
        predictor = Mock()
        animated = upload("PNG", (16, 16), save_all=True,
                          append_images=[Image.new("RGB", (16, 16), "red")])
        async with client(lambda _: predictor) as session:
            cases = [
                (("bad.png", b"", "image/png"), 400),
                (("bad.png", upload()[1][:48], "image/png"), 400),
                (("bad.jpg", b"not-a-jpeg", "image/jpeg"), 400),
                (("fake.png", upload("TIFF")[1], "image/png"), 415),
                (("data.txt", b"not an image", "text/plain"), 415),
                (animated, 415),
            ]
            for file, status in cases:
                with self.subTest(name=file[0]):
                    response = await request(session, file)
                    self.assertEqual(response.status_code, status)
                    self.assertTrue(ErrorResponse.model_validate(response.json()).detail)
        predictor.assert_not_called()

    async def test_single_file_required(self):
        async with client(lambda _: lambda image: InferenceResult(detections=[])) as session:
            for fields in ([], [("other", upload())], [("file", upload()), ("file", upload())],
                           [("file", upload()), ("other", upload())]):
                response = await session.post("/api/predict", files=fields)
                self.assertEqual(response.status_code, 422)
                ErrorResponse.model_validate(response.json())

    async def test_large_image_rejected_before_decoding(self):
        # Only change the BMP header so the test never allocates a large image.
        header = bytearray(upload("BMP", (2, 2))[1])
        header[18:22] = (8000).to_bytes(4, "little")
        header[22:26] = (5001).to_bytes(4, "little")
        predictor = Mock()
        async with client(lambda _: predictor) as session:
            response = await request(session, ("large.bmp", bytes(header), "image/bmp"))
            self.assertEqual(response.status_code, 413)
        predictor.assert_not_called()

    async def test_missing_weights_and_restart(self):
        loader = Mock(side_effect=FileNotFoundError("private-directory"))
        with self.assertLogs(LOG, "WARNING") as logs:
            async with client(loader) as session:
                health = await session.get("/api/health")
                self.assertEqual(health.status_code, 200)
                self.assertFalse(health.json()["model_loaded"])
                self.assertEqual((await session.get("/api/datasets/fmpd")).json()["images"], 293)
                response = await request(session)
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.json(), sample("unavailable"))
                ErrorResponse.model_validate(response.json())
        self.assertNotIn("private-directory", str(logs.output))
        loader.assert_called_once()
        async with client(lambda _: lambda image: InferenceResult(detections=[])) as session:
            self.assertTrue((await session.get("/api/health")).json()["model_loaded"])
            self.assertEqual((await request(session)).status_code, 200)

    async def test_default_has_no_simulated_predictions(self):
        with self.assertLogs(LOG, "WARNING"):
            async with client() as session:
                self.assertEqual((await request(session)).status_code, 503)
                schema = (await session.get("/openapi.json")).json()
                self.assertIn("/api/predict", schema["paths"])

    async def test_request_id_and_sanitized_log(self):
        predictor = Mock(side_effect=RuntimeError("C:/private-directory/weights.pt"))
        with self.assertLogs(LOG, "INFO") as logs:
            async with client(lambda _: predictor) as session:
                bad = await request(session, ("private.png", b"secret-content", "image/png"))
                failed = await request(session)
        self.assertEqual((bad.status_code, failed.status_code), (400, 500))
        self.assertNotEqual(bad.headers["X-Request-ID"], failed.headers["X-Request-ID"])
        for response, kind in ((bad, "InvalidImage"), (failed, "RuntimeError")):
            line, = [line for line in logs.output if response.headers["X-Request-ID"] in line]
            self.assertIn("duration_ms=", line)
            self.assertIn(f"status={response.status_code}", line)
            self.assertIn(f"error_type={kind}", line)
        for private in ("secret-content", "private.png", "private-directory"):
            self.assertNotIn(private, str(logs.output) + failed.text + bad.text)

    async def test_invalid_model_output_is_not_an_empty_result(self):
        for item in (dict(TARGET, class_name=None), dict(TARGET, xyxy=[2, 2, 1, 1])):
            async with client(lambda _: lambda image: InferenceResult(detections=[item])) as session:
                response = await request(session)
                self.assertEqual(response.status_code, 500)
                self.assertNotIn("target_count", response.json())

    def test_configuration(self):
        with patch.dict(os.environ, {"AQUASCOPE_PORT": "8123", "AQUASCOPE_MODEL_DIR": "custom"}):
            self.assertEqual(settings(), (ROOT / "custom", 8123))
