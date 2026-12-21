"""Load the team's existing predictor on startup without importing it during tests."""
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path

from .prediction import InferenceResult, Predictor
from .schemas import CascadePrediction

DEFAULT_LOADER = "backend.cascade:Cascade"


@dataclass
class ConfiguredPredictor:
    infer: Callable
    device: str | None = None
    models: tuple[str, ...] = ()
    close: Callable[[], None] | None = None

    def __call__(self, image):
        result = self.infer(image)
        if isinstance(result, Mapping) and "boxes" in result:
            return CascadePrediction.model_validate(result)
        if isinstance(result, list):
            return InferenceResult(detections=result)
        return InferenceResult.model_validate(result)


def load_predictor(directory: Path, config: Mapping[str, str | None]) -> Predictor:
    entry = (config.get("AQUASCOPE_LOADER", DEFAULT_LOADER) or "").strip()
    module, _, name = entry.partition(":")
    if not name.isidentifier() or not all(part.isidentifier() for part in module.split(".")):
        raise ValueError("Expected module:factory")
    factory = getattr(import_module(module), name)
    model = factory(directory)
    method = (config.get("AQUASCOPE_PREDICT_METHOD") or "").strip()
    if entry == DEFAULT_LOADER and not method:
        method = "predict"
    if method and (not method.isidentifier() or method.startswith("_")):
        raise ValueError("Expected a public prediction method")
    infer = getattr(model, method) if method else model
    if not callable(infer):
        raise TypeError("Expected a callable prediction function")

    if entry == DEFAULT_LOADER:
        close = None
        if (model.device == "cuda" and method == "predict"
                and config.get("AQUASCOPE_PARALLEL", "1") == "1"):
            from .parallel_cascade import ParallelCascade

            infer = ParallelCascade(model)
            close = infer.close
        return ConfiguredPredictor(infer, model.device,
                                   ("joint-07-p2", "joint-13-bloom", "joint-11-mined"), close)
    return ConfiguredPredictor(infer)
