import json
from contextlib import asynccontextmanager
from uuid import UUID
from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from app.config import API_PREFIX
from app.database import Base, engine, get_session
from app.models import LLMArtifact
from app.repositories import LessonRepository
from app.schemas import ArtifactCreate, LessonCreate, LessonRead, NotebookEntryCreate
from app.services import LessonService

@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(engine)
    yield

app = FastAPI(title="Chalk API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
def repository(session: Session = Depends(get_session)): return LessonRepository(session)

@app.get("/health")
def health(): return {"status": "ok"}
@app.post(f"{API_PREFIX}/lessons", response_model=LessonRead, status_code=201)
def create_lesson(data: LessonCreate, repo: LessonRepository = Depends(repository)): return repo.create(data)
@app.get(f"{API_PREFIX}/lessons", response_model=list[LessonRead])
def list_lessons(repo: LessonRepository = Depends(repository)): return repo.list()
@app.post(f"{API_PREFIX}/lessons/{{lesson_id}}/notebook-entries", status_code=201)
def notebook(lesson_id: UUID, data: NotebookEntryCreate, repo: LessonRepository = Depends(repository)):
    LessonService(repo).lesson_or_404(lesson_id); return repo.add_notebook_entry(lesson_id, data)
@app.post(f"{API_PREFIX}/lessons/{{lesson_id}}/artifacts", status_code=201)
def artifact(lesson_id: UUID, data: ArtifactCreate, repo: LessonRepository = Depends(repository)):
    LessonService(repo).lesson_or_404(lesson_id); item = repo.add_artifact(lesson_id, data); return {"id": item.id, "payload": json.loads(item.payload)}
