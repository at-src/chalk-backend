from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


Color = Literal["ink", "blue", "red", "green", "orange", "purple", "gray"]
TextSize = Literal["s", "m", "l"]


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
    text: str = Field(min_length=1, max_length=90)
    at: Point
    size: TextSize
    color: Color
    align: Literal["left", "center"]


class EquationOperation(StrictModel):
    id: str = Field(pattern=r"^[a-z0-9_-]{1,48}$")
    op: Literal["equation"]
    latex: str = Field(min_length=1, max_length=240)
    at: Point
    width: float = Field(ge=10, le=82)
    color: Color
    align: Literal["left", "center"]


class LineOperation(StrictModel):
    id: str = Field(pattern=r"^[a-z0-9_-]{1,48}$")
    op: Literal["line", "arrow"]
    start: Point
    end: Point
    label: str | None = Field(max_length=32)
    label_at: Point | None
    color: Color
    dashed: bool


class ShapeOperation(StrictModel):
    id: str = Field(pattern=r"^[a-z0-9_-]{1,48}$")
    op: Literal["box", "ellipse"]
    at: Point
    width: float = Field(ge=5, le=36)
    height: float = Field(ge=4, le=22)
    label: str | None = Field(max_length=32)
    color: Color


class DotOperation(StrictModel):
    id: str = Field(pattern=r"^[a-z0-9_-]{1,48}$")
    op: Literal["dot"]
    at: Point
    label: str | None = Field(max_length=32)
    label_at: Point | None
    color: Color


class EmphasisOperation(StrictModel):
    id: str = Field(pattern=r"^[a-z0-9_-]{1,48}$")
    op: Literal["highlight", "underline"]
    at: Point
    width: float = Field(ge=3, le=50)
    color: Color


class CurveOperation(StrictModel):
    id: str = Field(pattern=r"^[a-z0-9_-]{1,48}$")
    op: Literal["curve"]
    points: list[Point] = Field(min_length=3, max_length=10)
    label: str | None = Field(max_length=32)
    label_at: Point | None
    color: Color
    dashed: bool


class PolygonOperation(StrictModel):
    id: str = Field(pattern=r"^[a-z0-9_-]{1,48}$")
    op: Literal["polygon"]
    points: list[Point] = Field(min_length=3, max_length=8)
    label: str | None = Field(max_length=32)
    color: Color


class SketchStroke(StrictModel):
    points: list[Point] = Field(min_length=2, max_length=20)
    closed: bool


class SketchOperation(StrictModel):
    id: str = Field(pattern=r"^[a-z0-9_-]{1,48}$")
    op: Literal["sketch"]
    strokes: list[SketchStroke] = Field(min_length=1, max_length=10)
    label: str | None = Field(max_length=32)
    label_at: Point | None
    color: Color


class NotesOperation(StrictModel):
    id: str = Field(pattern=r"^[a-z0-9_-]{1,48}$")
    op: Literal["notes"]
    at: Point
    width: float = Field(ge=18, le=40)
    title: str = Field(min_length=1, max_length=28)
    lines: list[str] = Field(min_length=1, max_length=4)
    color: Color


class AxesOperation(StrictModel):
    id: str = Field(pattern=r"^[a-z0-9_-]{1,48}$")
    op: Literal["axes"]
    at: Point
    width: float = Field(ge=12, le=55)
    height: float = Field(ge=10, le=38)
    x_label: str | None = Field(max_length=20)
    y_label: str | None = Field(max_length=20)
    color: Color


class CalloutOperation(StrictModel):
    id: str = Field(pattern=r"^[a-z0-9_-]{1,48}$")
    op: Literal["callout"]
    around: Point
    target: Point
    label_at: Point
    label: str = Field(min_length=1, max_length=44)
    color: Color


BoardOperation = (
    ClearOperation
    | TextOperation
    | EquationOperation
    | LineOperation
    | ShapeOperation
    | DotOperation
    | EmphasisOperation
    | CurveOperation
    | PolygonOperation
    | SketchOperation
    | NotesOperation
    | AxesOperation
    | CalloutOperation
)


class LessonBeat(StrictModel):
    id: str = Field(pattern=r"^[a-z0-9_-]{1,48}$")
    goal: str = Field(min_length=1, max_length=160)
    narration: str = Field(min_length=1, max_length=500)
    notebook_note: str = Field(min_length=1, max_length=220)
    layout_mode: Literal["diagram", "equations", "graph", "flow", "comparison"]
    page_break_before: bool
    board_ops: list[BoardOperation] = Field(min_length=1, max_length=8)


class BoardRenderResult(StrictModel):
    board_ops: list[BoardOperation] = Field(min_length=1, max_length=8)


class LessonSource(StrictModel):
    title: str = Field(min_length=1, max_length=160)
    url: str = Field(min_length=8, max_length=1000)


class LessonPlan(StrictModel):
    title: str = Field(min_length=1, max_length=80)
    lesson_kicker: str = Field(min_length=1, max_length=42)
    board_intro: str = Field(min_length=1, max_length=160)
    density: Literal["concise", "balanced", "detailed"]
    beats: list[LessonBeat] = Field(min_length=1, max_length=5)
    sources: list[LessonSource] = Field(max_length=6)


class LessonTurnRequest(StrictModel):
    input_id: UUID
    density_preference: Literal["adaptive", "concise", "balanced", "detailed"] = "adaptive"


class LearnerMemory(StrictModel):
    level: str | None = Field(default=None, max_length=100)
    goals: list[str] = Field(default_factory=list, max_length=5)
    mastered: list[str] = Field(default_factory=list, max_length=8)
    struggling: list[str] = Field(default_factory=list, max_length=8)
    pace_notes: str | None = Field(default=None, max_length=180)
    last_topic: str | None = Field(default=None, max_length=100)


class MemoryCoachResult(StrictModel):
    memory: LearnerMemory
    suggestions: list[str] = Field(min_length=3, max_length=3)
