"""Prediction response contract shared with the UI and acceptance tests."""
from typing import Annotated, Literal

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


class Prediction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    threshold: float
    boxes: list[Box]
    target_count: int = Field(ge=0)
    non_target_count: int = Field(ge=0)

    @model_validator(mode="after")
    def check_results(self):
        targets = sum(box.label == "target" for box in self.boxes)
        if (targets, len(self.boxes) - targets) != (self.target_count, self.non_target_count):
            raise ValueError("Inconsistent counts")
        if len({box.id for box in self.boxes}) != len(self.boxes):
            raise ValueError("Duplicate box ID")
        if self.threshold != THRESHOLD or any(box.score < THRESHOLD for box in self.boxes):
            raise ValueError("Invalid detection threshold or score")
        for box in self.boxes:
            left, top, right, bottom = box.xyxy
            if not (0 <= left < right <= self.width and 0 <= top < bottom <= self.height):
                raise ValueError("Invalid original image coordinates")
        return self


class ErrorResponse(BaseModel):
    detail: str
