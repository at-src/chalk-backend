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

class LearnerInputCreate(BaseModel):
    text: str = Field(min_length=1, max_length=12_000)
    source: str = Field(pattern="^(text|voice)$")
    transcript_id: str | None = Field(default=None, max_length=255)

class LearnerInputRead(BaseModel):
    id: UUID
    lesson_id: UUID
    text: str
    source: str
    created_at: datetime

class ArtifactCreate(BaseModel):
    artifact_type: str
    payload: dict
    model: str | None = None
