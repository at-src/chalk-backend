from datetime import datetime
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field

class ProfileCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=80)

class ProfileRead(ProfileCreate):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    memory_summary: str | None
    created_at: datetime

class LessonCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    subject: str | None = None
    profile_id: UUID
class LessonRead(LessonCreate):
    model_config = ConfigDict(from_attributes=True)
    profile_id: UUID | None = None
    id: UUID
    status: str
    created_at: datetime

class LessonUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=255)

class NotebookEntryCreate(BaseModel):
    entry_type: str
    content: str

class NotebookEntryRead(NotebookEntryCreate):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    lesson_id: UUID
    created_at: datetime

class LessonPageSnapshot(BaseModel):
    id: str
    page_number: int
    goal: str
    note: str
    narration: str
    operations: list[dict]
    audio_clips: list[dict] = Field(default_factory=list)

class LessonSourceRead(BaseModel):
    title: str
    url: str

class LessonSnapshot(BaseModel):
    lesson: LessonRead
    notebook_entries: list[NotebookEntryRead]
    board_state: dict
    lesson_pages: list[LessonPageSnapshot]
    sources: list[LessonSourceRead]

class BoardSelectionPoint(BaseModel):
    x: float = Field(ge=0, le=100)
    y: float = Field(ge=0, le=75)

class BoardSelection(BaseModel):
    x: float = Field(ge=0, le=100)
    y: float = Field(ge=0, le=75)
    left: float | None = Field(default=None, ge=0, le=100)
    top: float | None = Field(default=None, ge=0, le=75)
    right: float | None = Field(default=None, ge=0, le=100)
    bottom: float | None = Field(default=None, ge=0, le=75)
    points: list[BoardSelectionPoint] = Field(default_factory=list, max_length=120)
    page_number: int | None = Field(default=None, ge=1)
    source: str | None = Field(default=None, pattern="^(board_text|user_ink)$")
    element_id: str | None = Field(default=None, max_length=100)
    label: str | None = Field(default=None, max_length=160)

class LearnerInputCreate(BaseModel):
    text: str = Field(min_length=1, max_length=12_000)
    source: str = Field(pattern="^(text|voice)$")
    transcript_id: str | None = Field(default=None, max_length=255)
    attachment_ids: list[UUID] = Field(default_factory=list, max_length=6)
    board_selection: BoardSelection | None = None

class LearnerInputRead(BaseModel):
    id: UUID
    lesson_id: UUID
    text: str
    source: str
    created_at: datetime

class AttachmentRead(BaseModel):
    id: UUID
    name: str
    media_type: str
    size_bytes: int

class ArtifactCreate(BaseModel):
    artifact_type: str
    payload: dict
    model: str | None = None
