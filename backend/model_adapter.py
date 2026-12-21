"""Load the team's existing predictor on startup without importing it during tests."""
from collections.abc import Mapping
from importlib import import_module
from pathlib import Path

from .prediction import InferenceResult, Predictor


def load_predictor(directory: Path, config: Mapping[str, str | None]) -> Predictor:
    entry = (config.get("AQUASCOPE_LOADER") or "").strip()
    module, _, name = entry.partition(":")
    if not name.isidentifier() or not all(part.isidentifier() for part in module.split(".")):
        raise ValueError("Expected module:factory")
    factory = getattr(import_module(module), name)
    model = factory(directory)
    method = (config.get("AQUASCOPE_PREDICT_METHOD") or "").strip()
    if method and (not method.isidentifier() or method.startswith("_")):
        raise ValueError("Expected a public prediction method")
    infer = getattr(model, method) if method else model
    if not callable(infer):
        raise TypeError("Expected a callable prediction function")

    def run(image):
        result = infer(image)
        if isinstance(result, list):
            return InferenceResult(detections=result)
        return InferenceResult.model_validate(result)

    return run
