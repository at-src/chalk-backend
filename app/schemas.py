from datetime import datetime
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field

class LessonCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    subject: str | None = None
class LessonRead(LessonCreate):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    status: str
    created_at: datetime
class NotebookEntryCreate(BaseModel):
    entry_type: str
    content: str

class NotebookEntryRead(NotebookEntryCreate):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    lesson_id: UUID
    created_at: datetime

class BoardSelection(BaseModel):
    x: float = Field(ge=0, le=100)
    y: float = Field(ge=0, le=75)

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
