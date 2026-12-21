"""CPU-only API tests. No model files, torch or network required."""
import io
import json
import os
import sys
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock, patch

import httpx
from fastapi import HTTPException, UploadFile
from PIL import Image

from backend.prediction import InferenceResult
from backend.schemas import ErrorResponse, Prediction
from backend.service import LOG, ROOT, create_app, process_upload, settings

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
    async def test_cascade_edge_roundoff_and_invalid_boxes(self):
        from backend.model_adapter import ConfiguredPredictor

        data = dict(sample("cascade"), width=1002, height=1002)
        edge = data["boxes"][-1]
        # Float32 result of resizing an 800px boundary back to 1002px.
        edge["xyxy"] = [510, 380, 1002.0000610351562, 1002.0000610351562]
        async with client(lambda _: ConfiguredPredictor(lambda image: data)) as session:
            image = upload(size=(1002, 1002))
            response = await request(session, image)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["boxes"][-1]["xyxy"], [510, 380, 1002, 1002])
            for invalid in ([510, 380, 1003, 1002], [1002, 380, 1002.000061, 1002]):
                edge["xyxy"] = invalid
                self.assertEqual((await request(session, image)).status_code, 500)

    async def test_cuda_parallel_lifetime_and_serial_switch(self):
        module = ModuleType("backend.cascade")
        model = Mock(device="cuda")
        model.predict.return_value = sample("cascade-empty")
        module.Cascade = Mock(return_value=model)
        scheduler = ModuleType("backend.parallel_cascade")
        runner = Mock(return_value=sample("cascade"))
        scheduler.ParallelCascade = Mock(return_value=runner)
        with patch.dict(sys.modules, {module.__name__: module, scheduler.__name__: scheduler}):
            with patch("backend.service.configuration", return_value={}):
                async with client() as session:
                    for _ in range(2):
                        self.assertEqual((await request(session)).json(), sample("cascade"))
                    runner.close.assert_not_called()
                runner.close.assert_called_once()
                module.Cascade.assert_called_once()
            with patch("backend.service.configuration", return_value={"AQUASCOPE_PARALLEL": "0"}):
                async with client() as session:
                    self.assertEqual((await request(session)).json(), sample("cascade-empty"))
            scheduler.ParallelCascade.assert_called_once_with(model)
            model.predict.assert_called_once()

    async def test_default_cascade_preserves_final_results(self):
        module = ModuleType("backend.cascade")
        model = Mock(device="cpu")
        model.predict.side_effect = [sample("cascade"), sample("cascade-empty")]
        module.Cascade = Mock(return_value=model)
        with patch.dict(sys.modules, {module.__name__: module}), patch(
            "backend.service.configuration", return_value={}
        ):
            async with client() as session:
                health = (await session.get("/api/health")).json()
                self.assertTrue(health["model_loaded"])
                self.assertEqual(health["device"], "cpu")
                self.assertEqual(len(health["models"]), 3)
                for name in ("cascade", "cascade-empty"):
                    response = await request(session)
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.json(), sample(name))
        module.Cascade.assert_called_once_with(ROOT / "models")
        self.assertEqual(model.predict.call_count, 2)

    async def test_inconsistent_final_results_are_errors(self):
        module = ModuleType("backend.cascade")
        model = Mock(device="cpu")
        model.predict.side_effect = [dict(sample("cascade"), target_count=3),
                                     dict(sample("cascade"), width=641)]
        module.Cascade = Mock(return_value=model)
        with patch.dict(sys.modules, {module.__name__: module}), patch(
            "backend.service.configuration", return_value={}
        ):
            async with client() as session:
                for case in ("count", "dimensions"):
                    with self.subTest(case=case):
                        response = await request(session)
                        self.assertEqual(response.status_code, 500)
                        self.assertEqual(set(response.json()), {"detail"})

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
                (upload("PNG", (1001, 1)), 400),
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
        header[18:22] = (6000).to_bytes(4, "little")
        header[22:26] = (4001).to_bytes(4, "little")
        predictor = Mock()
        async with client(lambda _: predictor) as session:
            response = await request(session, ("large.bmp", bytes(header), "image/bmp"))
            self.assertEqual(response.status_code, 413)
        predictor.assert_not_called()

    def test_oversize_upload_rejected_before_decode(self):
        with io.BytesIO() as data, self.assertRaises(HTTPException) as error:
            process_upload(UploadFile(data, size=32 * 1024 * 1024 + 1), None)
        self.assertEqual(error.exception.status_code, 413)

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
        with self.assertLogs(LOG, "WARNING"), patch.dict(os.environ, {"AQUASCOPE_LOADER": ""}):
            async with client() as session:
                self.assertEqual((await request(session)).status_code, 503)
                schema = (await session.get("/openapi.json")).json()
                self.assertIn("/api/predict", schema["paths"])

    async def test_configured_factory_called_once_and_no_source_changes_needed(self):
        module = ModuleType("team_fixture")
        module.load = Mock(return_value=lambda image: [TARGET, OTHER])
        env = {"AQUASCOPE_LOADER": "team_fixture:load", "AQUASCOPE_PREDICT_METHOD": ""}
        with patch.dict(sys.modules, {module.__name__: module}), patch.dict(os.environ, env):
            async with client(model_dir=Path("models")) as session:
                self.assertTrue((await session.get("/api/health")).json()["model_loaded"])
                for _ in range(2):
                    self.assertEqual((await request(session)).json(), sample("success"))
        module.load.assert_called_once_with(Path("models"))

    async def test_configured_class_and_method(self):
        module = ModuleType("team_fixture")
        module.Cascade = Mock(return_value=Mock(recognize=lambda image: {"detections": []}))
        env = {"AQUASCOPE_LOADER": "team_fixture:Cascade", "AQUASCOPE_PREDICT_METHOD": "recognize"}
        with patch.dict(sys.modules, {module.__name__: module}), patch.dict(os.environ, env):
            async with client(model_dir=ROOT / "models") as session:
                self.assertEqual((await request(session)).json(), sample("empty"))

    async def test_incomplete_loader_configuration_is_unavailable(self):
        with self.assertLogs(LOG, "WARNING"):
            for entry in ("bad-entry", "missing_team_module:load"):
                with patch.dict(os.environ, {"AQUASCOPE_LOADER": entry}):
                    async with client(model_dir=Path("missing")) as session:
                        self.assertFalse((await session.get("/api/health")).json()["model_loaded"])
                        self.assertEqual((await request(session)).status_code, 503)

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

    async def test_predictor_http_error_does_not_expose_model_details(self):
        predictor = Mock(side_effect=HTTPException(
            status_code=500, detail="private-model-path", headers={"X-Debug": "private-model-path"}
        ))
        with self.assertLogs(LOG, "INFO") as logs:
            async with client(lambda _: predictor) as session:
                response = await request(session)
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("private-model-path", response.text + str(response.headers) + str(logs.output))
        self.assertIn(response.headers["X-Request-ID"], str(logs.output))

    async def test_non_callable_loader_is_unavailable(self):
        with self.assertLogs(LOG, "WARNING"):
            async with client(lambda _: None) as session:
                self.assertFalse((await session.get("/api/health")).json()["model_loaded"])
                self.assertEqual((await request(session)).status_code, 503)

    async def test_shutdown_resets_readiness(self):
        app = create_app(lambda _: lambda image: InferenceResult(detections=[]))
        self.assertIsNone(app.state.predictor)
        async with app.router.lifespan_context(app):
            self.assertTrue(callable(app.state.predictor))
        self.assertIsNone(app.state.predictor)

    async def test_partial_boxes_are_clipped_to_oriented_image(self):
        result = InferenceResult(detections=[dict(OTHER, xyxy=[-10, -20, 670, 500])])
        async with client(lambda _: lambda image: result) as session:
            response = await request(session)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["boxes"][0]["xyxy"], [0, 0, 640, 480])

    def test_environment_overrides_config_and_rejects_invalid_port(self):
        config = {"AQUASCOPE_PORT": "8100", "AQUASCOPE_MODEL_DIR": "example"}
        with patch("backend.service.dotenv_values", return_value=config), patch.dict(
            os.environ, {"AQUASCOPE_PORT": "8123"}, clear=True
        ):
            self.assertEqual(settings(), (ROOT / "example", 8123))
            for value in ("0", "65536", "not-a-port"):
                with self.subTest(value=value), patch.dict(os.environ, {"AQUASCOPE_PORT": value}):
                    with self.assertRaises(ValueError):
                        settings()
