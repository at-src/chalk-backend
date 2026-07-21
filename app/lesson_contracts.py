from typing import Annotated, Literal, Union
from uuid import UUID
from pydantic import BaseModel, Field


class Point(BaseModel):
    x: float = Field(ge=0, le=100)
    y: float = Field(ge=0, le=75)


class ClearOperation(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9_-]{1,48}$")
    op: Literal["clear"]


class TextOperation(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9_-]{1,48}$")
    op: Literal["text"]
    text: str = Field(min_length=1, max_length=180)
    at: Point
    size: Literal["s", "m", "l"]
    color: Literal["ink", "blue", "red", "green", "orange", "purple", "gray"]


class LineOperation(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9_-]{1,48}$")
    op: Literal["line", "arrow"]
    start: Point
    end: Point
    label: str | None = Field(max_length=80)
    color: Literal["ink", "blue", "red", "green", "orange", "purple", "gray"]
    dashed: bool


class ShapeOperation(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9_-]{1,48}$")
    op: Literal["box", "ellipse"]
    at: Point
    width: float = Field(gt=1, le=70)
    height: float = Field(gt=1, le=50)
    label: str | None = Field(max_length=80)
    color: Literal["ink", "blue", "red", "green", "orange", "purple", "gray"]


class DotOperation(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9_-]{1,48}$")
    op: Literal["dot"]
    at: Point
    label: str | None = Field(max_length=80)
    color: Literal["ink", "blue", "red", "green", "orange", "purple", "gray"]


class HighlightOperation(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9_-]{1,48}$")
    op: Literal["highlight"]
    at: Point
    width: float = Field(gt=1, le=70)
    color: Literal["blue", "red", "green", "orange", "purple"]


BoardOperation = Annotated[
    Union[ClearOperation, TextOperation, LineOperation, ShapeOperation, DotOperation, HighlightOperation],
    Field(discriminator="op"),
]


class LessonBeat(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9_-]{1,48}$")
    goal: str = Field(min_length=1, max_length=220)
    narration_brief: str = Field(min_length=1, max_length=600)
    notebook_note: str = Field(min_length=1, max_length=300)
    board_ops: list[BoardOperation] = Field(min_length=1, max_length=6)


class LessonPlan(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    lesson_kicker: str = Field(min_length=1, max_length=50)
    board_intro: str = Field(min_length=1, max_length=220)
    density: Literal["concise", "balanced", "detailed"]
    beats: list[LessonBeat] = Field(min_length=1, max_length=4)


class LessonTurnRequest(BaseModel):
    input_id: UUID
    density_preference: Literal["adaptive", "concise", "balanced", "detailed"] = "adaptive"
