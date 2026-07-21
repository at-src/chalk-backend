# Chalk backend

FastAPI + SQLite API for Chalk lessons, saved learner inputs, and future LLM artifacts.

```powershell
python -m venv C:\hack\.venvs\chalk-backend
C:\hack\.venvs\chalk-backend\Scripts\Activate.ps1
cd C:\hack\chalk-backend
pip install -e .
Copy-Item .env.example .env
uvicorn app.main:app --reload
```

Set `OPENAI_API_KEY` in `.env` before using live voice input. This is the only
place a secret is configured; the browser never receives the OpenAI API key.

The frontend calls `POST /api/v1/realtime/offer` with its browser WebRTC offer.
The backend exchanges that offer with OpenAI Realtime, while the browser streams
audio directly to the established WebRTC connection. OpenAI server VAD creates
natural speech turns and the completed transcript is saved through
`POST /api/v1/lessons/{lesson_id}/inputs`.

Up to six image attachments per learner turn are accepted as JPEG, PNG, WebP, or GIF files up to 10 MB each at
`POST /api/v1/lessons/{lesson_id}/attachments`. They are stored under
`data/uploads/` (ignored by Git), indexed as lesson artifacts, and linked to
the next text or voice input for the future multimodal lesson engine.
