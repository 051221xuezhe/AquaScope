"""AquaScope prediction service. Start with python -m backend.service."""
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from dotenv import dotenv_values
from fastapi import FastAPI, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile as FormFile
from starlette.exceptions import HTTPException as HTTPError

from . import main
from .images import decode_image
from .model_adapter import DEFAULT_LOADER, ConfiguredPredictor, load_predictor
from .prediction import Loader, Predictor, predict
from .schemas import CascadePrediction, ErrorResponse, Prediction

ROOT = Path(__file__).resolve().parents[1]
LOG = logging.getLogger("uvicorn.error.aquascope")
NOT_READY = "模型尚未就绪，请检查服务配置。"


class PredictorError(Exception):
    """Prevent the predictor from overriding the service's public HTTP response."""


def configuration():
    return {**dotenv_values(ROOT / "backend" / ".env"), **os.environ}


def settings() -> tuple[Path, int]:
    env = configuration()
    directory = ROOT / (env.get("AQUASCOPE_MODEL_DIR") or "models")
    port = int(env.get("AQUASCOPE_PORT") or "8000")
    if not 1 <= port <= 65535:
        raise ValueError("Invalid AQUASCOPE_PORT")
    return directory, port


def process_upload(file: UploadFile, predictor: Predictor | None) -> Prediction | CascadePrediction:
    if file.size is not None and file.size > 32 * 1024 * 1024:
        raise HTTPException(413, "图片文件不能超过 32 MiB")
    with main.inference_lock, decode_image(file.file, file.content_type) as image:
        if predictor is None:
            raise HTTPException(503, NOT_READY)
        try:
            return predict(image, predictor)
        except HTTPError as exc:
            # Only the API may provide public error messages and response headers.
            raise PredictorError from exc


def create_app(loader: Loader | None = None, *, model_dir: Path | None = None) -> FastAPI:
    """Use the configured factory unless a test supplies its own loader."""
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.predictor = None
        env = configuration()
        if loader is None and not (env.get("AQUASCOPE_LOADER", DEFAULT_LOADER) or "").strip():
            LOG.warning("model_loaded=false reason=loader_unavailable")
        else:
            try:
                directory = model_dir if model_dir is not None else settings()[0]
                predictor = loader(directory) if loader is not None else load_predictor(directory, env)
                if not callable(predictor):
                    raise TypeError("Expected a predictor")
                app.state.predictor = predictor
            except Exception as exc:
                LOG.warning("model_loaded=false reason=%s", type(exc).__name__)
        try:
            yield
        finally:
            current = app.state.predictor
            app.state.predictor = None
            if isinstance(current, ConfiguredPredictor) and current.close is not None:
                current.close()

    app = FastAPI(title=main.app.title, version=main.app.version, lifespan=lifespan)
    app.state.predictor = None
    app.add_api_route("/api/datasets/fmpd", main.summary, methods=["GET"])

    @app.middleware("http")
    async def trace_request(request: Request, call_next):
        request_id = uuid4().hex
        start = perf_counter()
        try:
            response = await call_next(request)
        except Exception as exc:
            request.state.error_type = type(exc).__name__
            response = JSONResponse({"detail": "服务处理失败，请按请求编号排查。"}, status_code=500)
        response.headers["X-Request-ID"] = request_id
        route = request.scope.get("route")
        LOG.info("request_id=%s method=%s route=%s duration_ms=%.2f status=%d error_type=%s",
                 request_id, request.method, getattr(route, "path", "-"),
                 (perf_counter() - start) * 1000, response.status_code,
                 getattr(request.state, "error_type", "-"))
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError):
        request.state.error_type = "InvalidUpload"
        return JSONResponse({"detail": "请使用 file 字段上传一张图片。"}, status_code=422)

    @app.exception_handler(HTTPError)
    async def http_error(request: Request, exc: HTTPError):
        request.state.error_type = {
            400: "InvalidImage", 413: "ImageTooLarge", 415: "UnsupportedFormat",
            422: "InvalidUpload", 503: "ModelNotReady",
        }.get(exc.status_code, "HTTPError")
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=exc.headers)

    @app.get("/api/health")
    def health():
        predictor = app.state.predictor
        configured = isinstance(predictor, ConfiguredPredictor)
        return {**main.health(), "model_loaded": predictor is not None,
                "device": predictor.device if configured else None,
                "models": predictor.models if configured else []}

    @app.post("/api/predict", response_model=Prediction | CascadePrediction,
              responses={code: {"model": ErrorResponse} for code in (400, 413, 415, 422, 500, 503)})
    async def upload(request: Request, file: UploadFile):
        form = await request.form()
        if len(form.getlist("file")) != 1 or sum(
            isinstance(value, FormFile) for _, value in form.multi_items()
        ) != 1:
            raise HTTPException(422, "每次只能上传一张图片。")
        return await run_in_threadpool(process_upload, file, app.state.predictor)

    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=settings()[1], access_log=False)
