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
class ArtifactCreate(BaseModel):
    artifact_type: str
    payload: dict
    model: str | None = None
