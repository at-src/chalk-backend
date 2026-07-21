import base64
import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
import httpx
from fastapi import HTTPException
from app.config import CHALK_PLANNER_MODEL, OPENAI_API_KEY, UPLOADS_DIRECTORY
from app.lesson_contracts import LessonBeat, LessonPlan, LessonTurnRequest
from app.lesson_prompts import NARRATOR_INSTRUCTIONS, PLANNER_INSTRUCTIONS
from app.repositories import LessonRepository
from app.schemas import ArtifactCreate, NotebookEntryCreate


class OpenAIResponsesClient:
    def __init__(self, api_key: str, model: str):
        self.api_key = api_key
        self.model = model
        self.headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}

    async def structured_plan(self, input_content: list[dict[str, Any],], board_state: dict[str, Any], density_preference: str) -> LessonPlan:
        payload = {
            "model": self.model,
            "instructions": PLANNER_INSTRUCTIONS,
            "input": [{"role": "user", "content": input_content + [{"type": "input_text", "text": f"Current board state: {json.dumps(board_state)}\nDensity preference: {density_preference}"}]}],
            "text": {"format": {"type": "json_schema", "name": "chalk_lesson_plan", "strict": True, "schema": LessonPlan.model_json_schema()}},
        }
        async with httpx.AsyncClient(timeout=60) as client:
            response = await client.post("https://api.openai.com/v1/responses", headers=self.headers, json=payload)
        response.raise_for_status()
        return LessonPlan.model_validate_json(self._output_text(response.json()))

    async def stream_narration(self, plan: LessonPlan, beat: LessonBeat) -> AsyncIterator[str]:
        payload = {
            "model": self.model,
            "stream": True,
            "instructions": NARRATOR_INSTRUCTIONS,
            "input": [{"role": "user", "content": [{"type": "input_text", "text": json.dumps({"lesson_title": plan.title, "lesson_intro": plan.board_intro, "beat": beat.model_dump(mode="json")})}]}],
        }
        async with httpx.AsyncClient(timeout=None) as client:
            async with client.stream("POST", "https://api.openai.com/v1/responses", headers=self.headers, json=payload) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    event = json.loads(line.removeprefix("data: "))
                    if event.get("type") == "response.output_text.delta":
                        yield event.get("delta", "")

    @staticmethod
    def _output_text(response: dict[str, Any]) -> str:
        for item in response.get("output", []):
            for content in item.get("content", []):
                if content.get("type") == "output_text":
                    return content.get("text", "")
        raise ValueError("OpenAI returned no structured lesson plan.")


class LessonTurnOrchestrator:
    def __init__(self, repository: LessonRepository):
        self.repository = repository

    async def stream(self, lesson_id, request: LessonTurnRequest) -> AsyncIterator[tuple[str, dict[str, Any]]]:
        if not OPENAI_API_KEY:
            raise HTTPException(503, "OPENAI_API_KEY is not configured. Add it to chalk-backend/.env.")
        learner_input = self.repository.get_notebook_entry(lesson_id, request.input_id)
        if not learner_input or learner_input.entry_type != "learner_input":
            raise HTTPException(404, "Learner input not found.")

        client = OpenAIResponsesClient(OPENAI_API_KEY, CHALK_PLANNER_MODEL)
        input_content = [{"type": "input_text", "text": learner_input.content}]
        for attachment in self.repository.get_input_attachments(lesson_id, request.input_id):
            input_content.append(self._image_content(attachment))

        previous_board = self.repository.latest_artifact_payload(lesson_id, "board_state") or {"version": 0, "ops": []}
        yield "turn.started", {"input_id": str(request.input_id), "board_version": previous_board["version"]}
        try:
            plan = await client.structured_plan(input_content, previous_board, request.density_preference)
        except (httpx.HTTPError, ValueError) as error:
            yield "turn.failed", {"message": f"Unable to plan this lesson: {error}"}
            return

        self.repository.add_artifact(lesson_id, ArtifactCreate(artifact_type="lesson_plan", model=CHALK_PLANNER_MODEL, payload=plan.model_dump(mode="json")))
        yield "lesson.ready", {"title": plan.title, "lesson_kicker": plan.lesson_kicker, "board_intro": plan.board_intro, "density": plan.density}

        board_ops = list(previous_board["ops"])
        board_version = previous_board["version"]
        for beat in plan.beats:
            yield "beat.ready", {"beat_id": beat.id, "goal": beat.goal}
            for operation in beat.board_ops:
                board_version += 1
                serialized = operation.model_dump(mode="json")
                board_ops.append(serialized)
                yield "board.op", {"beat_id": beat.id, "board_version": board_version, "operation": serialized}

            narration = ""
            try:
                async for delta in client.stream_narration(plan, beat):
                    narration += delta
                    yield "narration.delta", {"beat_id": beat.id, "text": delta}
            except httpx.HTTPError as error:
                yield "turn.failed", {"message": f"Narration stream stopped: {error}"}
                return
            self.repository.add_notebook_entry(lesson_id, NotebookEntryCreate(entry_type="generated_note", content=beat.notebook_note))
            self.repository.add_artifact(lesson_id, ArtifactCreate(artifact_type="lesson_beat", model=CHALK_PLANNER_MODEL, payload={"beat": beat.model_dump(mode="json"), "narration": narration}))
            yield "notebook.patch", {"beat_id": beat.id, "note": beat.notebook_note}
            yield "beat.completed", {"beat_id": beat.id}

        self.repository.add_artifact(lesson_id, ArtifactCreate(artifact_type="board_state", payload={"version": board_version, "ops": board_ops}))
        yield "turn.completed", {"board_version": board_version}

    def _image_content(self, attachment: dict[str, Any]) -> dict[str, Any]:
        path = UPLOADS_DIRECTORY / attachment["stored_name"]
        if not path.is_file():
            raise HTTPException(404, f"Attached image {attachment['name']} is unavailable.")
        encoded = base64.b64encode(path.read_bytes()).decode("ascii")
        return {"type": "input_image", "detail": "auto", "image_url": f"data:{attachment['media_type']};base64,{encoded}"}
