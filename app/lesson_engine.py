import asyncio
import base64
import json
import re
from collections import deque
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from uuid import uuid4
import httpx
from fastapi import HTTPException
from app.config import AUDIO_DIRECTORY, CHALK_PLANNER_MODEL, CHALK_REASONING_EFFORT, CHALK_TTS_MODEL, CHALK_TTS_VOICE, OPENAI_API_KEY, UPLOADS_DIRECTORY
from app.board_layout import board_should_turn_page, occupied_coordinate_ledger, operations_in_bounds, operations_near_point, page_start_is_self_contained, sanitize_operations
from app.lesson_contracts import BoardRenderResult, LessonBeat, LessonPlan, LessonTurnRequest, MemoryCoachResult
from app.lesson_prompts import MEMORY_COACH_INSTRUCTIONS, PLANNER_INSTRUCTIONS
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
        self.web_sources: list[str] = []

    async def stream_plan(self, input_content: list[dict[str, Any]], board_state: dict[str, Any], density_preference: str, lesson_context: str) -> AsyncIterator[str]:
        occupancy = occupied_coordinate_ledger(board_state.get("ops") or [])
        payload = {
            "model": self.model,
            "stream": True,
            "instructions": PLANNER_INSTRUCTIONS,
            "input": [{"role": "user", "content": input_content + [{"type": "input_text", "text": f"Recent lesson context:\n{lesson_context}\n\nCurrent board state: {json.dumps(board_state)}\n\nOccupied-coordinate ledger (unavailable rectangles as [left, top, right, bottom]): {json.dumps(occupancy)}\nDensity preference: {density_preference}"}]}],
            "text": {"format": {"type": "json_schema", "name": "chalk_lesson_plan", "strict": True, "schema": LessonPlan.model_json_schema()}},
            "tools": [{"type": "web_search", "search_context_size": "medium"}, {"type": "code_interpreter", "container": {"type": "auto"}}],
            "tool_choice": "auto",
            "include": ["web_search_call.action.sources"],
        }
        if self.model.startswith("gpt-5.6"):
            payload["reasoning"] = {"effort": CHALK_REASONING_EFFORT}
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
                    if event.get("type") == "response.output_item.done":
                        item = event.get("item") or {}
                        action = item.get("action") or {}
                        for source in action.get("sources") or []:
                            url = source.get("url")
                            if isinstance(url, str) and url not in self.web_sources:
                                self.web_sources.append(url)

    async def update_memory(self, learner_name: str, question: str, taught: str, current_memory: dict[str, Any]) -> MemoryCoachResult:
        payload = {
            "model": self.model,
            "instructions": MEMORY_COACH_INSTRUCTIONS,
            "input": [{"role": "user", "content": [{"type": "input_text", "text": f"Learner: {learner_name}\nLearner asked: {question}\nChalk taught: {taught[:2400]}\nCurrent memory: {json.dumps(current_memory, ensure_ascii=False)[:1600]}"}]}],
            "text": {"format": {"type": "json_schema", "name": "chalk_memory_update", "strict": True, "schema": MemoryCoachResult.model_json_schema()}},
        }
        if self.model.startswith("gpt-5.6"):
            payload["reasoning"] = {"effort": "low"}
        async with httpx.AsyncClient(timeout=90) as client:
            response = await client.post("https://api.openai.com/v1/responses", headers=self.headers, json=payload)
        if response.is_error:
            raise HTTPException(502, f"Memory update failed ({response.status_code}).")
        body = response.json()
        output_text = "".join(
            content.get("text", "")
            for item in body.get("output", [])
            for content in item.get("content", [])
            if content.get("type") == "output_text"
        )
        return MemoryCoachResult.model_validate_json(output_text)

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


def _board_context(operations: list[dict[str, Any]]) -> str:
    if not operations:
        return "(empty)"
    parts: list[str] = []
    for operation in operations[-16:]:
        kind = str(operation.get("op") or "")
        if kind == "clear":
            parts = []
            continue
        bits = [kind]
        label = operation.get("text") or operation.get("label") or operation.get("title") or operation.get("latex")
        if label:
            bits.append(json.dumps(str(label)[:32], ensure_ascii=False))
        point = operation.get("at")
        if point:
            bits.append(f"at[{round(point['x'])},{round(point['y'])}]")
        elif operation.get("points"):
            xs = [point["x"] for point in operation["points"]]
            ys = [point["y"] for point in operation["points"]]
            bits.append(f"area[{round(min(xs))},{round(min(ys))}-{round(max(xs))},{round(max(ys))}]")
        elif operation.get("strokes"):
            points = [point for stroke in operation["strokes"] for point in stroke.get("points") or []]
            if points:
                xs = [point["x"] for point in points]
                ys = [point["y"] for point in points]
                bits.append(f"area[{round(min(xs))},{round(min(ys))}-{round(max(xs))},{round(max(ys))}]")
        elif operation.get("start") and operation.get("end"):
            start, end = operation["start"], operation["end"]
            bits.append(f"[{round(start['x'])},{round(start['y'])}]->[{round(end['x'])},{round(end['y'])}]")
        if operation.get("width"):
            bits.append(f"w{round(operation['width'])}h{round(operation.get('height', 0))}")
        parts.append(" ".join(bits))
    return "; ".join(parts) if parts else "(empty)"


async def _use_planned_board(beat: LessonBeat) -> BoardRenderResult:
    return BoardRenderResult(board_ops=beat.board_ops)


@dataclass
class PendingStep:
    beat: LessonBeat
    audio_task: asyncio.Task[dict[str, Any]]
    board_task: asyncio.Task[BoardRenderResult]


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
        previous_board = self.repository.latest_artifact_payload(lesson_id, "board_state") or {"version": 0, "ops": []}
        if "page_number" not in previous_board:
            previous_board["page_number"] = max(1, len(self.repository.list_artifacts(lesson_id, "lesson_beat")))
        selection = self.repository.get_input_board_selection(lesson_id, request.input_id)
        if selection:
            selected_board = previous_board
            selected_page = selection.get("page_number")
            if selected_page and selected_page != previous_board.get("page_number"):
                page_artifacts = self.repository.list_artifacts(lesson_id, "lesson_beat")
                for legacy_index, artifact in reversed(list(enumerate(page_artifacts, start=1))):
                    payload = json.loads(artifact.payload)
                    artifact_page = int(payload.get("board_page") or legacy_index)
                    if artifact_page == int(selected_page):
                        selected_board = {"page_number": selected_page, "ops": payload.get("board_snapshot", [])}
                        break
            has_area = all(selection.get(key) is not None for key in ("left", "top", "right", "bottom"))
            element_id = selection.get("element_id")
            exact = [operation for operation in selected_board.get("ops", []) if element_id and operation.get("id") == element_id]
            resolved = [{"id": operation.get("id", ""), "type": operation.get("op", ""), "label": str(operation.get("text") or operation.get("label") or operation.get("title") or operation.get("latex") or operation.get("op", ""))[:90]} for operation in exact]
            if not resolved:
                resolved = operations_in_bounds(selected_board.get("ops", []), selection["left"], selection["top"], selection["right"], selection["bottom"]) if has_area else operations_near_point(selected_board.get("ops", []), selection["x"], selection["y"])
            detail = f" Nearby board elements: {json.dumps(resolved, ensure_ascii=False)}." if resolved else " No nearby labeled element was resolved, so use the coordinate and board state carefully."
            page_detail = f" on Board {selected_page}" if selected_page else ""
            area_detail = f" with bounds left={selection['left']:.1f}, top={selection['top']:.1f}, right={selection['right']:.1f}, bottom={selection['bottom']:.1f}" if has_area else ""
            selected_kind = "one of their own pen strokes in the attached board image" if selection.get("source") == "user_ink" else f"the board text {json.dumps(selection.get('label') or '', ensure_ascii=False)}"
            input_content.append({"type": "input_text", "text": f"The learner selected {selected_kind} at x={selection['x']:.1f}, y={selection['y']:.1f}{area_detail}{page_detail}.{detail} Address that selected object directly. Selected board state: {json.dumps(selected_board, ensure_ascii=False)}"})
            self.repository.add_artifact(lesson_id, ArtifactCreate(artifact_type="board_selection_resolution", payload={"notebook_entry_id": str(request.input_id), "selection": selection, "board_page": selected_page, "elements": resolved}))

        lesson = self.repository.get(lesson_id)
        recent_entries = self.repository.list_notebook_entries(lesson_id)[-14:]
        current_context = "\n".join(
            f"{entry.entry_type}: {entry.content[:600]}"
            for entry in recent_entries
            if entry.id != request.input_id and entry.entry_type in {"learner_input", "lesson_transcript", "generated_note"}
        ) or "No earlier conversation."
        earlier_context = "No earlier lessons."
        if lesson and lesson.profile_id:
            profile = self.repository.get_profile(lesson.profile_id)
            memories = self.repository.recent_profile_context(lesson.profile_id, lesson_id)
            if memories:
                earlier_context = "\n".join(f"{title}: {entry.content[:300]}" for entry, title in reversed(memories))
            learner_name = profile.name if profile else "the learner"
        else:
            learner_name = "the learner"
        learner_memory = self.repository.get_profile_memory(lesson.profile_id) if lesson and lesson.profile_id else {}
        lesson_context = f"Learner: {learner_name}\nStored learner memory:\n{json.dumps(learner_memory, ensure_ascii=False)}\n\nCurrent lesson:\n{current_context}\n\nRelevant earlier lessons:\n{earlier_context}"
        board_ops = list(previous_board["ops"])
        board_version = previous_board["version"]
        board_page = int(previous_board.get("page_number") or 1)
        parser = LessonStepParser()
        pending_steps: deque[PendingStep] = deque()
        emitted_lesson = False
        raw_plan = ""
        yield "turn.started", {"input_id": str(request.input_id), "board_version": board_version}

        try:
            async for delta in planner.stream_plan(input_content, previous_board, request.density_preference, lesson_context):
                raw_plan += delta
                for beat in parser.feed(delta):
                    board_task = asyncio.create_task(_use_planned_board(beat))
                    pending_steps.append(PendingStep(beat=beat, audio_task=asyncio.create_task(speech.synthesize(beat.narration)), board_task=board_task))
                metadata = parser.metadata()
                if metadata and not emitted_lesson:
                    yield "lesson.ready", metadata
                    emitted_lesson = True
                while pending_steps and pending_steps[0].audio_task.done():
                    event, board_version, board_page = await self._emit_step(lesson_id, pending_steps.popleft(), board_version, board_page, board_ops)
                    yield event
        except asyncio.CancelledError:
            for pending in pending_steps:
                pending.audio_task.cancel()
                pending.board_task.cancel()
            raise
        except (httpx.HTTPError, ValueError) as error:
            yield "turn.failed", {"message": f"Unable to generate this lesson: {error}"}
            return

        if not emitted_lesson:
            yield "turn.failed", {"message": "The lesson plan did not contain usable lesson metadata."}
            return
        try:
            while pending_steps:
                event, board_version, board_page = await self._emit_step(lesson_id, pending_steps.popleft(), board_version, board_page, board_ops)
                yield event
        except asyncio.CancelledError:
            for pending in pending_steps:
                pending.audio_task.cancel()
                pending.board_task.cancel()
            raise

        self.repository.add_artifact(lesson_id, ArtifactCreate(artifact_type="lesson_plan", model=CHALK_PLANNER_MODEL, payload={"raw": raw_plan}))
        self.repository.add_artifact(lesson_id, ArtifactCreate(artifact_type="board_state", payload={"version": board_version, "page_number": board_page, "ops": board_ops}))
        plan = LessonPlan.model_validate_json(raw_plan)
        sources = [source.model_dump(mode="json") for source in plan.sources]
        known_urls = {source["url"] for source in sources}
        for url in planner.web_sources:
            if url not in known_urls:
                sources.append({"title": urlparse(url).netloc.removeprefix("www.") or "Source", "url": url})
                known_urls.add(url)
        previous_sources = (self.repository.latest_artifact_payload(lesson_id, "web_sources") or {}).get("sources", [])
        combined_sources = []
        for source in [*previous_sources, *sources]:
            if source.get("url") and source["url"] not in {item["url"] for item in combined_sources}:
                combined_sources.append(source)
        if combined_sources:
            self.repository.add_artifact(lesson_id, ArtifactCreate(artifact_type="web_sources", payload={"sources": combined_sources[:12]}))
            yield "sources.updated", {"sources": combined_sources[:12]}
        self.repository.update_status(lesson_id, "saved")
        yield "turn.completed", {"board_version": board_version}
        if lesson and lesson.profile_id:
            try:
                taught = " ".join(beat.narration for beat in plan.beats)
                coach = await planner.update_memory(learner_name, learner_input.content, taught, learner_memory)
                self.repository.update_profile_memory(lesson.profile_id, coach.memory.model_dump(mode="json"))
                yield "memory.updated", {"memory": coach.memory.model_dump(mode="json"), "suggestions": coach.suggestions}
            except (httpx.HTTPError, HTTPException, ValueError):
                pass

    async def _emit_step(self, lesson_id, pending: PendingStep, board_version: int, board_page: int, board_ops: list[dict[str, Any]]) -> tuple[tuple[str, dict[str, Any]], int, int]:
        try:
            audio = await pending.audio_task
        except httpx.HTTPError as error:
            return ("turn.failed", {"message": f"Voice generation failed: {error}"}), board_version, board_page
        try:
            rendered = await pending.board_task
            raw_operations = [operation.model_dump(mode="json") for operation in rendered.board_ops]
        except (httpx.HTTPError, HTTPException, ValueError):
            raw_operations = [operation.model_dump(mode="json") for operation in pending.beat.board_ops]
        if pending.beat.layout_mode == "equations":
            equations = [operation for operation in raw_operations if operation.get("op") == "equation"]
            existing_equations = [operation for operation in board_ops if operation.get("op") == "equation" and operation.get("at")]
            next_row = 20 if not existing_equations else max(operation["at"]["y"] for operation in existing_equations) + 10
            for index, operation in enumerate(equations):
                operation["at"] = {"x": 50, "y": next_row + index * 10}
                operation["width"] = 82
                operation["align"] = "center"
        for index, operation in enumerate(raw_operations, start=1):
            operation["id"] = f"v{board_version + index}-{operation['id']}"[:48]
        clean_page_ops = sanitize_operations(raw_operations, existing_operations=[])
        content_ops = [operation for operation in raw_operations if operation["op"] != "clear"]
        summary_only = bool(content_ops and all(operation["op"] == "notes" for operation in content_ops))
        requested_page_turn = bool(board_ops and not summary_only and any(operation["op"] == "clear" for operation in raw_operations))
        planned_page_turn = bool(board_ops and pending.beat.page_break_before and page_start_is_self_contained(clean_page_ops))
        automatic_page_turn = bool(not summary_only and board_should_turn_page(board_ops, clean_page_ops))
        if requested_page_turn or planned_page_turn or automatic_page_turn:
            board_page += 1
            if pending.beat.layout_mode == "equations":
                equations = [operation for operation in content_ops if operation.get("op") == "equation" and operation.get("at")]
                if equations:
                    first_y = min(operation["at"]["y"] for operation in equations)
                    for operation in equations:
                        operation["at"] = {"x": 50, "y": 20 + operation["at"]["y"] - first_y}
                        operation["width"] = 82
                        operation["align"] = "center"
            serialized_ops = [{"id": f"v{board_version + 1}-page-{board_page}", "op": "clear"}, *sanitize_operations(content_ops, existing_operations=[])]
        else:
            serialized_ops = sanitize_operations(raw_operations, existing_operations=board_ops)
        for operation in serialized_ops:
            if operation["op"] == "clear":
                board_ops.clear()
            else:
                board_ops.append(operation)
            board_version += 1
        clip = self.repository.add_artifact(lesson_id, ArtifactCreate(artifact_type="speech_clip", model=CHALK_TTS_MODEL, payload=audio))
        self.repository.add_notebook_entry(lesson_id, NotebookEntryCreate(entry_type="generated_note", content=pending.beat.notebook_note))
        self.repository.add_notebook_entry(lesson_id, NotebookEntryCreate(entry_type="lesson_transcript", content=pending.beat.narration))
        board_snapshot = [dict(operation) for operation in board_ops]
        self.repository.add_artifact(lesson_id, ArtifactCreate(artifact_type="lesson_beat", model=CHALK_PLANNER_MODEL, payload={"beat": pending.beat.model_dump(mode="json"), "operations": serialized_ops, "board_snapshot": board_snapshot, "board_version": board_version, "board_page": board_page, "audio_clip_id": str(clip.id)}))
        return ("step.ready", {"beat_id": pending.beat.id, "goal": pending.beat.goal, "narration": pending.beat.narration, "notebook_note": pending.beat.notebook_note, "operations": serialized_ops, "board_snapshot": board_snapshot, "board_version": board_version, "board_page": board_page, "audio_url": f"/api/v1/lessons/{lesson_id}/audio/{clip.id}"}), board_version, board_page

    def _image_content(self, attachment: dict[str, Any]) -> dict[str, Any]:
        path = UPLOADS_DIRECTORY / attachment["stored_name"]
        if not path.is_file():
            raise HTTPException(404, f"Attached image {attachment['name']} is unavailable.")
        encoded = base64.b64encode(path.read_bytes()).decode("ascii")
        return {"type": "input_image", "detail": "auto", "image_url": f"data:{attachment['media_type']};base64,{encoded}"}
