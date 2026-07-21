import json
from uuid import UUID
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.models import Lesson, NotebookEntry, LLMArtifact
from app.schemas import LessonCreate, NotebookEntryCreate, ArtifactCreate

class LessonRepository:
    def __init__(self, session: Session): self.session = session
    def create(self, data: LessonCreate):
        item = Lesson(**data.model_dump()); self.session.add(item); self.session.commit(); self.session.refresh(item); return item
    def list(self): return list(self.session.scalars(select(Lesson).order_by(Lesson.created_at.desc())))
    def get(self, lesson_id: UUID): return self.session.get(Lesson, lesson_id)
    def add_notebook_entry(self, lesson_id: UUID, data: NotebookEntryCreate):
        item = NotebookEntry(lesson_id=lesson_id, **data.model_dump()); self.session.add(item); self.session.commit(); self.session.refresh(item); return item
    def add_artifact(self, lesson_id: UUID, data: ArtifactCreate):
        item = LLMArtifact(lesson_id=lesson_id, artifact_type=data.artifact_type, model=data.model, payload=json.dumps(data.payload)); self.session.add(item); self.session.commit(); self.session.refresh(item); return item
