import json
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID, uuid4
import httpx
from fastapi import Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.responses import StreamingResponse
from fastapi.responses import JSONResponse
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session
from app.config import ALLOWED_ORIGINS, API_PREFIX, AUDIO_DIRECTORY, CHALK_REALTIME_MODEL, DEMO_ACCESS_CODE, OPENAI_API_KEY, UPLOADS_DIRECTORY
from app.database import Base, engine, get_session
from app.models import LLMArtifact
from app.repositories import LessonRepository
from app.schemas import ArtifactCreate, AttachmentRead, LearnerInputCreate, LearnerInputRead, LessonCreate, LessonRead, LessonSnapshot, LessonUpdate, NotebookEntryCreate, NotebookEntryRead, ProfileCreate, ProfileRead
from app.services import LessonService
from app.lesson_contracts import LessonTurnRequest
from app.lesson_engine import LessonTurnOrchestrator

@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(engine)
    if "profile_id" not in {column["name"] for column in inspect(engine).get_columns("lessons")}:
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE lessons ADD COLUMN profile_id CHAR(32)"))
    yield

app = FastAPI(title="Chalk API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.middleware("http")
async def require_demo_access(request: Request, call_next):
    path = request.url.path
    public_asset = request.method == "GET" and ("/audio/" in path or "/attachments/" in path)
    if not DEMO_ACCESS_CODE or request.method == "OPTIONS" or path == "/health" or path == f"{API_PREFIX}/access" or public_asset:
        return await call_next(request)
    if path.startswith(API_PREFIX):
        supplied = request.headers.get("X-Chalk-Demo-Access", "")
        if not secrets.compare_digest(supplied, DEMO_ACCESS_CODE):
            return JSONResponse({"detail": "Valid Chalk demo access is required."}, status_code=401)
    return await call_next(request)

@app.post(f"{API_PREFIX}/access")
async def verify_demo_access(payload: dict):
    supplied = str(payload.get("access_code", ""))
    if DEMO_ACCESS_CODE and not secrets.compare_digest(supplied, DEMO_ACCESS_CODE):
        raise HTTPException(401, "That access code is not valid.")
    return {"status": "ok"}

def repository(session: Session = Depends(get_session)): return LessonRepository(session)

def sse(event: str, payload: dict): return f"event: {event}\ndata: {json.dumps(payload)}\n\n"

IMAGE_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif"}
MAX_IMAGE_BYTES = 10 * 1024 * 1024

@app.post(f"{API_PREFIX}/realtime/offer", response_class=Response)
async def create_realtime_offer(payload: dict):
    if not OPENAI_API_KEY:
        raise HTTPException(503, "OPENAI_API_KEY is not configured. Add it to chalk-backend/.env.")
    offer = payload.get("sdp")
    if not isinstance(offer, str) or not offer:
        raise HTTPException(422, "A WebRTC SDP offer is required.")

    session = {
        "type": "realtime",
        "model": CHALK_REALTIME_MODEL,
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
                files={
                    "sdp": (None, offer, "application/sdp"),
                    "session": (None, json.dumps(session), "application/json"),
                },
            )
        response.raise_for_status()
    except httpx.HTTPStatusError as error:
        detail = error.response.text[:500]
        raise HTTPException(502, f"OpenAI rejected the Realtime session ({error.response.status_code}): {detail}") from error
    except httpx.HTTPError as error:
        raise HTTPException(502, "Could not connect to OpenAI Realtime.") from error
    return Response(content=response.text, media_type="application/sdp")

@app.get("/health")
def health(): return {"status": "ok"}
@app.post(f"{API_PREFIX}/profiles", response_model=ProfileRead, status_code=201)
def create_profile(data: ProfileCreate, repo: LessonRepository = Depends(repository)): return repo.create_or_get_profile(data.name)
@app.get(f"{API_PREFIX}/profiles", response_model=list[ProfileRead])
def list_profiles(repo: LessonRepository = Depends(repository)): return repo.list_profiles()
@app.get(f"{API_PREFIX}/profiles/{{profile_id}}", response_model=ProfileRead)
def get_profile(profile_id: UUID, repo: LessonRepository = Depends(repository)):
    profile = repo.get_profile(profile_id)
    if not profile: raise HTTPException(404, "Profile not found.")
    return profile
@app.delete(f"{API_PREFIX}/profiles/{{profile_id}}/memory", response_model=ProfileRead)
def forget_profile_memory(profile_id: UUID, repo: LessonRepository = Depends(repository)):
    profile = repo.forget_profile_memory(profile_id)
    if not profile: raise HTTPException(404, "Profile not found.")
    return profile
@app.post(f"{API_PREFIX}/lessons", response_model=LessonRead, status_code=201)
def create_lesson(data: LessonCreate, repo: LessonRepository = Depends(repository)):
    if not repo.get_profile(data.profile_id): raise HTTPException(422, "A valid Chalk profile is required.")
    return repo.create(data)
@app.patch(f"{API_PREFIX}/lessons/{{lesson_id}}", response_model=LessonRead)
def update_lesson(lesson_id: UUID, data: LessonUpdate, repo: LessonRepository = Depends(repository)):
    lesson = repo.update_title(lesson_id, data.title)
    if not lesson: raise HTTPException(404, "Lesson not found.")
    return lesson
@app.get(f"{API_PREFIX}/lessons", response_model=list[LessonRead])
def list_lessons(profile_id: UUID | None = None, repo: LessonRepository = Depends(repository)): return repo.list(profile_id)
@app.get(f"{API_PREFIX}/lessons/{{lesson_id}}/snapshot", response_model=LessonSnapshot)
def lesson_snapshot(lesson_id: UUID, repo: LessonRepository = Depends(repository)):
    lesson = LessonService(repo).lesson_or_404(lesson_id)
    pages: dict[int, dict] = {}
    legacy_page = 0
    for artifact in repo.list_artifacts(lesson_id, "lesson_beat"):
        payload = json.loads(artifact.payload)
        beat = payload.get("beat", {})
        if payload.get("board_page") is None:
            legacy_page += 1
            page_number = legacy_page
        else:
            page_number = int(payload["board_page"])
        audio_url = f"{API_PREFIX}/lessons/{lesson_id}/audio/{payload['audio_clip_id']}" if payload.get("audio_clip_id") else None
        page = pages.setdefault(page_number, {"id": f"board-{page_number}", "page_number": page_number, "goal": beat.get("goal", "Saved board"), "note": "", "narration": "", "operations": [], "audio_clips": [], "board_version": 0})
        page["goal"] = beat.get("goal") or page["goal"]
        page["note"] = "\n".join(filter(None, [page["note"], beat.get("notebook_note", "")]))
        page["narration"] = "\n\n".join(filter(None, [page["narration"], beat.get("narration", "")]))
        page["operations"] = payload.get("board_snapshot", [])
        page["board_version"] = max(page["board_version"], int(payload.get("board_version", 0)))
        if audio_url:
            page["audio_clips"].append({"id": str(artifact.id), "goal": beat.get("goal", "Lesson step"), "note": beat.get("notebook_note", ""), "narration": beat.get("narration", ""), "operations": payload.get("operations", beat.get("board_ops", [])), "board_snapshot": payload.get("board_snapshot", []), "audio_url": audio_url, "board_page": page_number})
    beats = sorted(pages.values(), key=lambda item: item["page_number"])
    for page in beats:
        page.pop("board_version", None)
    sources = (repo.latest_artifact_payload(lesson_id, "web_sources") or {}).get("sources", [])
    return {"lesson": lesson, "notebook_entries": repo.list_notebook_entries(lesson_id), "board_state": repo.latest_artifact_payload(lesson_id, "board_state") or {"version": 0, "ops": []}, "lesson_pages": beats, "sources": sources}
@app.get(f"{API_PREFIX}/lessons/{{lesson_id}}/notebook-entries", response_model=list[NotebookEntryRead])
def list_notebook_entries(lesson_id: UUID, repo: LessonRepository = Depends(repository)):
    LessonService(repo).lesson_or_404(lesson_id)
    return repo.list_notebook_entries(lesson_id)
@app.post(f"{API_PREFIX}/lessons/{{lesson_id}}/attachments", response_model=AttachmentRead, status_code=201)
async def upload_attachment(lesson_id: UUID, image: UploadFile = File(...), repo: LessonRepository = Depends(repository)):
    LessonService(repo).lesson_or_404(lesson_id)
    if image.content_type not in IMAGE_TYPES:
        raise HTTPException(415, "Only JPEG, PNG, WebP, and GIF images are supported.")
    content = await image.read(MAX_IMAGE_BYTES + 1)
    if len(content) > MAX_IMAGE_BYTES:
        raise HTTPException(413, "Image files must be 10 MB or smaller.")
    if not content:
        raise HTTPException(422, "The image file is empty.")
    UPLOADS_DIRECTORY.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid4().hex}{IMAGE_TYPES[image.content_type]}"
    (UPLOADS_DIRECTORY / stored_name).write_bytes(content)
    display_name = Path(image.filename or "image").name
    item = repo.add_artifact(lesson_id, ArtifactCreate(artifact_type="image_attachment", payload={"stored_name": stored_name, "name": display_name, "media_type": image.content_type, "size_bytes": len(content)}))
    return {"id": item.id, "name": display_name, "media_type": image.content_type, "size_bytes": len(content)}
@app.get(f"{API_PREFIX}/lessons/{{lesson_id}}/attachments/{{attachment_id}}")
def get_attachment(lesson_id: UUID, attachment_id: UUID, repo: LessonRepository = Depends(repository)):
    item = repo.get_artifact(lesson_id, attachment_id)
    if not item or item.artifact_type != "image_attachment":
        raise HTTPException(404, "Attachment not found.")
    payload = json.loads(item.payload)
    path = UPLOADS_DIRECTORY / payload["stored_name"]
    if not path.is_file():
        raise HTTPException(404, "Attachment file not found.")
    return FileResponse(path, media_type=payload["media_type"], filename=payload["name"])
@app.get(f"{API_PREFIX}/lessons/{{lesson_id}}/audio/{{clip_id}}")
def get_speech_clip(lesson_id: UUID, clip_id: UUID, repo: LessonRepository = Depends(repository)):
    item = repo.get_artifact(lesson_id, clip_id)
    if not item or item.artifact_type != "speech_clip":
        raise HTTPException(404, "Speech clip not found.")
    payload = json.loads(item.payload)
    path = AUDIO_DIRECTORY / payload["stored_name"]
    if not path.is_file():
        raise HTTPException(404, "Speech clip file not found.")
    return FileResponse(path, media_type=payload["media_type"], filename="chalk-narration.mp3")
@app.post(f"{API_PREFIX}/lessons/{{lesson_id}}/notebook-entries", status_code=201)
def notebook(lesson_id: UUID, data: NotebookEntryCreate, repo: LessonRepository = Depends(repository)):
    LessonService(repo).lesson_or_404(lesson_id); return repo.add_notebook_entry(lesson_id, data)
@app.post(f"{API_PREFIX}/lessons/{{lesson_id}}/inputs", response_model=LearnerInputRead, status_code=201)
def persist_input(lesson_id: UUID, data: LearnerInputCreate, repo: LessonRepository = Depends(repository)):
    LessonService(repo).lesson_or_404(lesson_id)
    for attachment_id in data.attachment_ids:
        attachment = repo.get_artifact(lesson_id, attachment_id)
        if not attachment or attachment.artifact_type != "image_attachment":
            raise HTTPException(422, "Each attachment must belong to this lesson.")
    item = repo.add_learner_input(lesson_id, data)
    return {"id": item.id, "lesson_id": lesson_id, "text": item.content, "source": data.source, "created_at": item.created_at}
@app.post(f"{API_PREFIX}/lessons/{{lesson_id}}/turns/stream")
async def stream_lesson_turn(lesson_id: UUID, data: LessonTurnRequest, repo: LessonRepository = Depends(repository)):
    LessonService(repo).lesson_or_404(lesson_id)
    orchestrator = LessonTurnOrchestrator(repo)
    async def event_stream():
        try:
            async for event, payload in orchestrator.stream(lesson_id, data):
                yield sse(event, payload)
        except HTTPException as error:
            yield sse("turn.failed", {"message": str(error.detail)})
        except Exception:
            yield sse("turn.failed", {"message": "The lesson stream stopped unexpectedly."})
    return StreamingResponse(event_stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
@app.post(f"{API_PREFIX}/lessons/{{lesson_id}}/artifacts", status_code=201)
def artifact(lesson_id: UUID, data: ArtifactCreate, repo: LessonRepository = Depends(repository)):
    LessonService(repo).lesson_or_404(lesson_id); item = repo.add_artifact(lesson_id, data); return {"id": item.id, "payload": json.loads(item.payload)}
