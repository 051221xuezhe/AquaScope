"""Prediction response contract shared with the UI and acceptance tests."""
from typing import Annotated, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, model_validator

THRESHOLD = 0.5
Score = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
Coordinates = tuple[FiniteFloat, FiniteFloat, FiniteFloat, FiniteFloat]


class Detection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    xyxy: Coordinates
    label: Literal["target", "non-target"]
    score: Score
    class_name: str | None = None
    class_score: Score | None = None


class Box(Detection):
    id: int = Field(gt=0)
    class_name: str | None
    class_score: Score | None

    @model_validator(mode="after")
    def check_classification(self):
        if self.label == "target":
            if not self.class_name or not self.class_name.strip() or self.class_score is None:
                raise ValueError("Missing target classification")
        elif self.class_name is not None or self.class_score is not None:
            raise ValueError("Unexpected non-target classification")
        return self


class CascadeBox(Detection):
    """The upstream cascade reports the verifier, not a species classification."""
    id: int = Field(gt=0)
    verifier: Literal["joint-11", "joint-13"] | None
    class_name: None
    class_score: None

    @model_validator(mode="after")
    def check_verifier(self):
        if (self.label == "target") != (self.verifier is not None):
            raise ValueError("Unexpected verifier for this label")
        return self


BoxType = TypeVar("BoxType", Box, CascadeBox)


class CountedResult(BaseModel, Generic[BoxType]):
    model_config = ConfigDict(extra="forbid")
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    threshold: float
    boxes: list[BoxType]
    target_count: int = Field(ge=0)
    non_target_count: int = Field(ge=0)

    @model_validator(mode="after")
    def check_results(self):
        targets = sum(box.label == "target" for box in self.boxes)
        if (targets, len(self.boxes) - targets) != (self.target_count, self.non_target_count):
            raise ValueError("Inconsistent counts")
        if len({box.id for box in self.boxes}) != len(self.boxes):
            raise ValueError("Duplicate box ID")
        if any(box.score < self.threshold for box in self.boxes):
            raise ValueError("Invalid detection threshold or score")
        for box in self.boxes:
            left, top, right, bottom = box.xyxy
            # TorchVision rescales clipped edges in float32. Allow one relative
            # float32 epsilon per axis, then validate the corrected geometry.
            dx, dy = self.width * 2**-23, self.height * 2**-23
            if -dx <= left and -dy <= top and right <= self.width + dx and bottom <= self.height + dy:
                left, top = max(0.0, left), max(0.0, top)
                right, bottom = min(float(self.width), right), min(float(self.height), bottom)
                box.xyxy = left, top, right, bottom
            if not (0 <= left < right <= self.width and 0 <= top < bottom <= self.height):
                raise ValueError("Invalid original image coordinates")
        return self


class Prediction(CountedResult[Box]):
    threshold: Literal[0.5]


class CascadePrediction(CountedResult[CascadeBox]):
    threshold: Literal[0.75]
    rejected_boxes: list[Coordinates]
    duplicate_boxes: list[Coordinates]


class ErrorResponse(BaseModel):
    detail: str
