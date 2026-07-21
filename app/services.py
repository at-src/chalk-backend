from uuid import UUID
from fastapi import HTTPException
from app.repositories import LessonRepository

class LessonService:
    def __init__(self, repository: LessonRepository): self.repository = repository
    def lesson_or_404(self, lesson_id: UUID):
        lesson = self.repository.get(lesson_id)
        if not lesson: raise HTTPException(404, "Lesson not found")
        return lesson
