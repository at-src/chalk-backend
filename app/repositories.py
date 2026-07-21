import json
from uuid import UUID
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.models import Lesson, NotebookEntry, LLMArtifact
from app.schemas import ArtifactCreate, LearnerInputCreate, LessonCreate, NotebookEntryCreate

class LessonRepository:
    def __init__(self, session: Session): self.session = session
    def create(self, data: LessonCreate):
        item = Lesson(**data.model_dump()); self.session.add(item); self.session.commit(); self.session.refresh(item); return item
    def list(self): return list(self.session.scalars(select(Lesson).order_by(Lesson.created_at.desc())))
    def get(self, lesson_id: UUID): return self.session.get(Lesson, lesson_id)
    def get_notebook_entry(self, lesson_id: UUID, entry_id: UUID):
        return self.session.scalar(select(NotebookEntry).where(NotebookEntry.id == entry_id, NotebookEntry.lesson_id == lesson_id))
    def list_notebook_entries(self, lesson_id: UUID):
        return list(self.session.scalars(select(NotebookEntry).where(NotebookEntry.lesson_id == lesson_id).order_by(NotebookEntry.created_at.asc())))
    def get_artifact(self, lesson_id: UUID, artifact_id: UUID):
        return self.session.scalar(select(LLMArtifact).where(LLMArtifact.id == artifact_id, LLMArtifact.lesson_id == lesson_id))
    def latest_artifact_payload(self, lesson_id: UUID, artifact_type: str):
        item = self.session.scalar(select(LLMArtifact).where(LLMArtifact.lesson_id == lesson_id, LLMArtifact.artifact_type == artifact_type).order_by(LLMArtifact.created_at.desc()))
        return json.loads(item.payload) if item else None
    def get_input_attachments(self, lesson_id: UUID, entry_id: UUID):
        links = self.session.scalars(select(LLMArtifact).where(LLMArtifact.lesson_id == lesson_id, LLMArtifact.artifact_type == "input_attachments")).all()
        attachment_ids = []
        for link in links:
            payload = json.loads(link.payload)
            if payload.get("notebook_entry_id") == str(entry_id): attachment_ids.extend(payload.get("attachment_ids", []))
        attachments = [self.get_artifact(lesson_id, UUID(item_id)) for item_id in attachment_ids]
        return [json.loads(item.payload) for item in attachments if item and item.artifact_type == "image_attachment"]
    def get_input_board_selection(self, lesson_id: UUID, entry_id: UUID):
        items = self.session.scalars(select(LLMArtifact).where(LLMArtifact.lesson_id == lesson_id, LLMArtifact.artifact_type == "input_board_selection")).all()
        for item in items:
            payload = json.loads(item.payload)
            if payload.get("notebook_entry_id") == str(entry_id): return payload.get("selection")
        return None
    def add_notebook_entry(self, lesson_id: UUID, data: NotebookEntryCreate):
        item = NotebookEntry(lesson_id=lesson_id, **data.model_dump()); self.session.add(item); self.session.commit(); self.session.refresh(item); return item
    def add_learner_input(self, lesson_id: UUID, data: LearnerInputCreate):
        item = NotebookEntry(lesson_id=lesson_id, entry_type="learner_input", content=data.text)
        self.session.add(item)
        self.session.flush()
        if data.source == "voice":
            self.session.add(LLMArtifact(lesson_id=lesson_id, artifact_type="voice_transcript", model="gpt-4o-transcribe", payload=json.dumps({"notebook_entry_id": str(item.id), "transcript_id": data.transcript_id, "text": data.text})))
        if data.attachment_ids:
            self.session.add(LLMArtifact(lesson_id=lesson_id, artifact_type="input_attachments", payload=json.dumps({"notebook_entry_id": str(item.id), "attachment_ids": [str(item_id) for item_id in data.attachment_ids]})))
        if data.board_selection:
            self.session.add(LLMArtifact(lesson_id=lesson_id, artifact_type="input_board_selection", payload=json.dumps({"notebook_entry_id": str(item.id), "selection": data.board_selection.model_dump()})))
        self.session.commit(); self.session.refresh(item); return item
    def add_artifact(self, lesson_id: UUID, data: ArtifactCreate):
        item = LLMArtifact(lesson_id=lesson_id, artifact_type=data.artifact_type, model=data.model, payload=json.dumps(data.payload)); self.session.add(item); self.session.commit(); self.session.refresh(item); return item
