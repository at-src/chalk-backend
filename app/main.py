import json
from contextlib import asynccontextmanager
from uuid import UUID
import httpx
from fastapi import Depends, FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from app.config import API_PREFIX, OPENAI_API_KEY
from app.database import Base, engine, get_session
from app.models import LLMArtifact
from app.repositories import LessonRepository
from app.schemas import ArtifactCreate, LearnerInputCreate, LearnerInputRead, LessonCreate, LessonRead, NotebookEntryCreate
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

@app.post(f"{API_PREFIX}/realtime/offer", response_class=Response)
async def create_realtime_offer(payload: dict):
    if not OPENAI_API_KEY:
        raise HTTPException(503, "OPENAI_API_KEY is not configured. Add it to chalk-backend/.env.")
    offer = payload.get("sdp")
    if not isinstance(offer, str) or not offer:
        raise HTTPException(422, "A WebRTC SDP offer is required.")

    session = {
        "type": "realtime",
        "model": "gpt-realtime",
        "output_modalities": ["text"],
        "audio": {
            "input": {
                "noise_reduction": {"type": "near_field"},
                "transcription": {"model": "gpt-4o-transcribe", "language": "en"},
                "turn_detection": {
                    "type": "server_vad",
                    "create_response": False,
                    "interrupt_response": False,
                    "prefix_padding_ms": 300,
                    "silence_duration_ms": 700,
                    "threshold": 0.5,
                },
            }
        },
    }
    try:
        async with httpx.AsyncClient(timeout=25) as client:
            response = await client.post(
                "https://api.openai.com/v1/realtime/calls",
                headers={"Authorization": f"Bearer {OPENAI_API_KEY}"},
                data={"session": json.dumps(session)},
                files={"sdp": ("offer.sdp", offer, "application/sdp")},
            )
        response.raise_for_status()
    except httpx.HTTPStatusError as error:
        raise HTTPException(502, f"OpenAI rejected the Realtime session ({error.response.status_code}).") from error
    except httpx.HTTPError as error:
        raise HTTPException(502, "Could not connect to OpenAI Realtime.") from error
    return Response(content=response.text, media_type="application/sdp")

@app.get("/health")
def health(): return {"status": "ok"}
@app.post(f"{API_PREFIX}/lessons", response_model=LessonRead, status_code=201)
def create_lesson(data: LessonCreate, repo: LessonRepository = Depends(repository)): return repo.create(data)
@app.get(f"{API_PREFIX}/lessons", response_model=list[LessonRead])
def list_lessons(repo: LessonRepository = Depends(repository)): return repo.list()
@app.post(f"{API_PREFIX}/lessons/{{lesson_id}}/notebook-entries", status_code=201)
def notebook(lesson_id: UUID, data: NotebookEntryCreate, repo: LessonRepository = Depends(repository)):
    LessonService(repo).lesson_or_404(lesson_id); return repo.add_notebook_entry(lesson_id, data)
@app.post(f"{API_PREFIX}/lessons/{{lesson_id}}/inputs", response_model=LearnerInputRead, status_code=201)
def persist_input(lesson_id: UUID, data: LearnerInputCreate, repo: LessonRepository = Depends(repository)):
    LessonService(repo).lesson_or_404(lesson_id)
    item = repo.add_learner_input(lesson_id, data)
    return {"id": item.id, "lesson_id": lesson_id, "text": item.content, "source": data.source, "created_at": item.created_at}
@app.post(f"{API_PREFIX}/lessons/{{lesson_id}}/artifacts", status_code=201)
def artifact(lesson_id: UUID, data: ArtifactCreate, repo: LessonRepository = Depends(repository)):
    LessonService(repo).lesson_or_404(lesson_id); item = repo.add_artifact(lesson_id, data); return {"id": item.id, "payload": json.loads(item.payload)}
