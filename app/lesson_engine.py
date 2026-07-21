import asyncio
import base64
import json
import re
from collections import deque
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4
import httpx
from fastapi import HTTPException
from app.config import AUDIO_DIRECTORY, CHALK_PLANNER_MODEL, CHALK_TTS_MODEL, CHALK_TTS_VOICE, OPENAI_API_KEY, UPLOADS_DIRECTORY
from app.board_layout import sanitize_operations
from app.lesson_contracts import LessonBeat, LessonPlan, LessonTurnRequest
from app.lesson_prompts import PLANNER_INSTRUCTIONS
from app.repositories import LessonRepository
from app.schemas import ArtifactCreate, NotebookEntryCreate


class LessonStepParser:
    def __init__(self):
        self.buffer = ""
        self.beats_started = False
        self.position = 0

    def feed(self, text: str) -> list[LessonBeat]:
        self.buffer += text
        if not self.beats_started:
            match = re.search(r'"beats"\s*:\s*\[', self.buffer)
            if not match:
                return []
            self.beats_started = True
            self.position = match.end()
        completed: list[LessonBeat] = []
        while self.position < len(self.buffer):
            character = self.buffer[self.position]
            if character == "{":
                payload, end = self._complete_object(self.position)
                if end is None:
                    break
                self.position = end
                if payload is not None:
                    completed.append(LessonBeat.model_validate(payload))
            elif character == "]":
                break
            else:
                self.position += 1
        return completed

    def metadata(self) -> dict[str, str] | None:
        values = {}
        for field in ("title", "lesson_kicker", "board_intro", "density"):
            match = re.search(rf'"{field}"\s*:\s*"((?:\\.|[^"\\])*)"', self.buffer)
            if not match:
                return None
            values[field] = json.loads(f'"{match.group(1)}"')
        return values

    def _complete_object(self, start: int) -> tuple[dict[str, Any] | None, int | None]:
        depth = 0
        in_string = False
        escaped = False
        for index in range(start, len(self.buffer)):
            character = self.buffer[index]
            if in_string:
                if escaped:
                    escaped = False
                elif character == "\\":
                    escaped = True
                elif character == '"':
                    in_string = False
                continue
            if character == '"':
                in_string = True
            elif character == "{":
                depth += 1
            elif character == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(self.buffer[start:index + 1]), index + 1
                    except json.JSONDecodeError:
                        return None, index + 1
        return None, None


class OpenAIResponsesClient:
    def __init__(self, api_key: str, model: str):
        self.headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        self.model = model

    async def stream_plan(self, input_content: list[dict[str, Any]], board_state: dict[str, Any], density_preference: str) -> AsyncIterator[str]:
        payload = {
            "model": self.model,
            "stream": True,
            "instructions": PLANNER_INSTRUCTIONS,
            "input": [{"role": "user", "content": input_content + [{"type": "input_text", "text": f"Current board state: {json.dumps(board_state)}\nDensity preference: {density_preference}"}]}],
            "text": {"format": {"type": "json_schema", "name": "chalk_lesson_plan", "strict": True, "schema": LessonPlan.model_json_schema()}},
        }
        async with httpx.AsyncClient(timeout=None) as client:
            async with client.stream("POST", "https://api.openai.com/v1/responses", headers=self.headers, json=payload) as response:
                if response.is_error:
                    detail = (await response.aread()).decode("utf-8", errors="replace")
                    raise HTTPException(502, f"OpenAI Responses request failed ({response.status_code}): {detail[:800]}")
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    event = json.loads(line.removeprefix("data: "))
                    if event.get("type") == "response.output_text.delta":
                        yield event.get("delta", "")


class OpenAISpeechService:
    def __init__(self, api_key: str):
        self.headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}

    async def synthesize(self, text: str) -> dict[str, Any]:
        payload = {"model": CHALK_TTS_MODEL, "voice": CHALK_TTS_VOICE, "input": text, "instructions": "Speak as a warm, clear tutor. Keep a natural pace and pause briefly after important ideas.", "response_format": "mp3"}
        async with httpx.AsyncClient(timeout=60) as client:
            response = await client.post("https://api.openai.com/v1/audio/speech", headers=self.headers, json=payload)
        response.raise_for_status()
        AUDIO_DIRECTORY.mkdir(parents=True, exist_ok=True)
        stored_name = f"{uuid4().hex}.mp3"
        (AUDIO_DIRECTORY / stored_name).write_bytes(response.content)
        return {"stored_name": stored_name, "media_type": "audio/mpeg", "text": text, "voice": CHALK_TTS_VOICE}


@dataclass
class PendingStep:
    beat: LessonBeat
    audio_task: asyncio.Task[dict[str, Any]]


class LessonTurnOrchestrator:
    def __init__(self, repository: LessonRepository):
        self.repository = repository

    async def stream(self, lesson_id, request: LessonTurnRequest) -> AsyncIterator[tuple[str, dict[str, Any]]]:
        if not OPENAI_API_KEY:
            raise HTTPException(503, "OPENAI_API_KEY is not configured. Add it to chalk-backend/.env.")
        learner_input = self.repository.get_notebook_entry(lesson_id, request.input_id)
        if not learner_input or learner_input.entry_type != "learner_input":
            raise HTTPException(404, "Learner input not found.")

        planner = OpenAIResponsesClient(OPENAI_API_KEY, CHALK_PLANNER_MODEL)
        speech = OpenAISpeechService(OPENAI_API_KEY)
        input_content = [{"type": "input_text", "text": learner_input.content}]
        for attachment in self.repository.get_input_attachments(lesson_id, request.input_id):
            input_content.append(self._image_content(attachment))
        selection = self.repository.get_input_board_selection(lesson_id, request.input_id)
        if selection:
            input_content.append({"type": "input_text", "text": f"The learner circled board coordinates x={selection['x']:.1f}, y={selection['y']:.1f}. Address that selected area directly."})

        previous_board = self.repository.latest_artifact_payload(lesson_id, "board_state") or {"version": 0, "ops": []}
        board_ops = list(previous_board["ops"])
        board_version = previous_board["version"]
        parser = LessonStepParser()
        pending_steps: deque[PendingStep] = deque()
        emitted_lesson = False
        raw_plan = ""
        yield "turn.started", {"input_id": str(request.input_id), "board_version": board_version}

        try:
            async for delta in planner.stream_plan(input_content, previous_board, request.density_preference):
                raw_plan += delta
                for beat in parser.feed(delta):
                    pending_steps.append(PendingStep(beat=beat, audio_task=asyncio.create_task(speech.synthesize(beat.narration))))
                metadata = parser.metadata()
                if metadata and not emitted_lesson:
                    yield "lesson.ready", metadata
                    emitted_lesson = True
                while pending_steps and pending_steps[0].audio_task.done():
                    event, board_version = await self._emit_step(lesson_id, pending_steps.popleft(), board_version, board_ops)
                    yield event
        except (httpx.HTTPError, ValueError) as error:
            yield "turn.failed", {"message": f"Unable to generate this lesson: {error}"}
            return

        if not emitted_lesson:
            yield "turn.failed", {"message": "The lesson plan did not contain usable lesson metadata."}
            return
        while pending_steps:
            event, board_version = await self._emit_step(lesson_id, pending_steps.popleft(), board_version, board_ops)
            yield event

        self.repository.add_artifact(lesson_id, ArtifactCreate(artifact_type="lesson_plan", model=CHALK_PLANNER_MODEL, payload={"raw": raw_plan}))
        self.repository.add_artifact(lesson_id, ArtifactCreate(artifact_type="board_state", payload={"version": board_version, "ops": board_ops}))
        yield "turn.completed", {"board_version": board_version}

    async def _emit_step(self, lesson_id, pending: PendingStep, board_version: int, board_ops: list[dict[str, Any]]) -> tuple[tuple[str, dict[str, Any]], int]:
        try:
            audio = await pending.audio_task
        except httpx.HTTPError as error:
            return ("turn.failed", {"message": f"Voice generation failed: {error}"}), board_version
        serialized_ops = sanitize_operations([operation.model_dump(mode="json") for operation in pending.beat.board_ops])
        for operation in serialized_ops:
            if operation["op"] == "clear":
                board_ops.clear()
            else:
                board_ops.append(operation)
            board_version += 1
        clip = self.repository.add_artifact(lesson_id, ArtifactCreate(artifact_type="speech_clip", model=CHALK_TTS_MODEL, payload=audio))
        self.repository.add_notebook_entry(lesson_id, NotebookEntryCreate(entry_type="generated_note", content=pending.beat.notebook_note))
        self.repository.add_notebook_entry(lesson_id, NotebookEntryCreate(entry_type="lesson_transcript", content=pending.beat.narration))
        self.repository.add_artifact(lesson_id, ArtifactCreate(artifact_type="lesson_beat", model=CHALK_PLANNER_MODEL, payload={"beat": pending.beat.model_dump(mode="json"), "audio_clip_id": str(clip.id)}))
        return ("step.ready", {"beat_id": pending.beat.id, "goal": pending.beat.goal, "narration": pending.beat.narration, "notebook_note": pending.beat.notebook_note, "operations": serialized_ops, "audio_url": f"/api/v1/lessons/{lesson_id}/audio/{clip.id}"}), board_version

    def _image_content(self, attachment: dict[str, Any]) -> dict[str, Any]:
        path = UPLOADS_DIRECTORY / attachment["stored_name"]
        if not path.is_file():
            raise HTTPException(404, f"Attached image {attachment['name']} is unavailable.")
        encoded = base64.b64encode(path.read_bytes()).decode("ascii")
        return {"type": "input_image", "detail": "auto", "image_url": f"data:{attachment['media_type']};base64,{encoded}"}
