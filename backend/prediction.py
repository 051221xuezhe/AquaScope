"""Service boundary for the team-provided single-image predictor."""
from collections.abc import Callable
from pathlib import Path

from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, FiniteFloat

from .schemas import THRESHOLD, Box, CascadePrediction, Detection, Prediction


class InferenceResult(BaseModel):
    """Model pixels = oriented image pixels * scale + padding, per axis."""

    model_config = ConfigDict(extra="forbid")
    detections: list[Detection]
    scale_x: FiniteFloat = Field(default=1, gt=0)
    scale_y: FiniteFloat = Field(default=1, gt=0)
    pad_left: FiniteFloat = 0
    pad_top: FiniteFloat = 0


Predictor = Callable[[Image.Image], InferenceResult | CascadePrediction]
Loader = Callable[[Path], Predictor]


def predict(image: Image.Image, predictor: Predictor) -> Prediction | CascadePrediction:
    width, height = image.size
    result = predictor(image)
    if isinstance(result, CascadePrediction):
        # Cascade already applied its own thresholds, routing, deduplication and counts.
        if (result.width, result.height) != (width, height):
            raise ValueError("Unexpected prediction dimensions")
        return result
    boxes = []
    for item in result.detections:
        if item.score < THRESHOLD:
            continue
        left, top, right, bottom = item.xyxy
        coords = (
            max(0, (left - result.pad_left) / result.scale_x),
            max(0, (top - result.pad_top) / result.scale_y),
            min(width, (right - result.pad_left) / result.scale_x),
            min(height, (bottom - result.pad_top) / result.scale_y),
        )
        boxes.append(Box(id=len(boxes) + 1, xyxy=coords, label=item.label,
                         score=item.score, class_name=item.class_name,
                         class_score=item.class_score))
    targets = sum(box.label == "target" for box in boxes)
    return Prediction(width=width, height=height, threshold=THRESHOLD, boxes=boxes,
                      target_count=targets, non_target_count=len(boxes) - targets)
