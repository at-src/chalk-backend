from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Point(StrictModel):
    x: float = Field(ge=0, le=100)
    y: float = Field(ge=0, le=75)


class ClearOperation(StrictModel):
    id: str = Field(pattern=r"^[a-z0-9_-]{1,48}$")
    op: Literal["clear"]


class TextOperation(StrictModel):
    id: str = Field(pattern=r"^[a-z0-9_-]{1,48}$")
    op: Literal["text"]
    text: str = Field(min_length=1, max_length=180)
    at: Point
    size: Literal["s", "m", "l"]
    color: Literal["ink", "blue", "red", "green", "orange", "purple", "gray"]


class LineOperation(StrictModel):
    id: str = Field(pattern=r"^[a-z0-9_-]{1,48}$")
    op: Literal["line", "arrow"]
    start: Point
    end: Point
    label: str | None = Field(max_length=80)
    color: Literal["ink", "blue", "red", "green", "orange", "purple", "gray"]
    dashed: bool


class ShapeOperation(StrictModel):
    id: str = Field(pattern=r"^[a-z0-9_-]{1,48}$")
    op: Literal["box", "ellipse"]
    at: Point
    width: float = Field(gt=1, le=70)
    height: float = Field(gt=1, le=50)
    label: str | None = Field(max_length=80)
    color: Literal["ink", "blue", "red", "green", "orange", "purple", "gray"]


class DotOperation(StrictModel):
    id: str = Field(pattern=r"^[a-z0-9_-]{1,48}$")
    op: Literal["dot"]
    at: Point
    label: str | None = Field(max_length=80)
    color: Literal["ink", "blue", "red", "green", "orange", "purple", "gray"]


class HighlightOperation(StrictModel):
    id: str = Field(pattern=r"^[a-z0-9_-]{1,48}$")
    op: Literal["highlight"]
    at: Point
    width: float = Field(gt=1, le=70)
    color: Literal["blue", "red", "green", "orange", "purple"]


class BoardOperation(StrictModel):
    id: str = Field(pattern=r"^[a-z0-9_-]{1,48}$")
    op: Literal["clear", "text", "line", "arrow", "box", "ellipse", "dot", "highlight"]
    text: str | None
    at: Point | None
    size: Literal["s", "m", "l"] | None
    color: Literal["ink", "blue", "red", "green", "orange", "purple", "gray"] | None
    start: Point | None
    end: Point | None
    label: str | None
    dashed: bool | None
    width: float | None
    height: float | None


class LessonBeat(StrictModel):
    id: str = Field(pattern=r"^[a-z0-9_-]{1,48}$")
    goal: str = Field(min_length=1, max_length=220)
    narration: str = Field(min_length=1, max_length=900)
    notebook_note: str = Field(min_length=1, max_length=300)
    board_ops: list[BoardOperation] = Field(min_length=1, max_length=6)


class LessonPlan(StrictModel):
    title: str = Field(min_length=1, max_length=100)
    lesson_kicker: str = Field(min_length=1, max_length=50)
    board_intro: str = Field(min_length=1, max_length=220)
    density: Literal["concise", "balanced", "detailed"]
    beats: list[LessonBeat] = Field(min_length=1, max_length=4)


class LessonTurnRequest(StrictModel):
    input_id: UUID
    density_preference: Literal["adaptive", "concise", "balanced", "detailed"] = "adaptive"
