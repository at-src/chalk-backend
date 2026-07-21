# Chalk Backend

FastAPI backend for Chalk, an interactive AI classroom that teaches through realtime voice, structured visual lessons, and persistent learner notebooks.

This repository contains the API, lesson engine, OpenAI integrations, persistence layer, and deployment configuration. The frontend is available at [at-src/chalk-frontend](https://github.com/at-src/chalk-frontend).

## Live demo

[https://chalk-demo.vercel.app](https://chalk-demo.vercel.app)

Judging credentials are provided privately through Devpost.

## Architecture

Chalk keeps the input, teaching, presentation, speech, and storage layers separate:

1. FastAPI accepts text, images, saved board context, and WebRTC session offers.
2. OpenAI Realtime handles low-latency voice input and server-side turn detection.
3. GPT-4o Transcribe produces finalized voice transcripts.
4. GPT-5.6 Terra plans the lesson and streams validated structured teaching events.
5. The board compiler validates coordinates, capacity, equations, and page transitions.
6. GPT-4o mini TTS produces paced narration for each teaching step.
7. SQLAlchemy stores profiles, learner inputs, lesson artifacts, notebook entries, transcripts, board state, memory, attachments, and audio metadata in SQLite.

The frontend receives complete server-sent events such as board operations, narration steps, notes, sources, and completion states. It never receives partial JSON or the OpenAI API key.

## GPT-5.6 usage

GPT-5.6 Terra is the core teacher and planner. It is meaningfully responsible for:

- Understanding the learner's topic, follow-up, images, selected board area, and prior context
- Choosing the teaching sequence and appropriate information density
- Producing narration and structured whiteboard operations
- Deciding when to use diagrams, labels, equations, examples, or additional board pages
- Writing notebook notes and suggestions for the next question
- Adapting short clarifications differently from full new lessons

The default model is `gpt-5.6-terra`, selected for a strong balance of teaching quality, latency, and cost. It can be changed with `CHALK_PLANNER_MODEL` without changing the lesson contract.

## How Codex was used

Codex supported the project from architecture through production deployment. It helped:

- Design the modular FastAPI service, repository boundaries, and SQLite schema
- Implement the Responses API streaming client, Realtime WebRTC exchange, transcription, and TTS layers
- Develop the structured lesson and board-operation contracts
- Debug streaming state, visual layout, audio pacing, follow-up context, persistence, and restoration
- Add profiles, learner memory, lesson history, image attachments, saved audio, and notebook artifacts
- Audit secrets and ensure API keys remain server-side
- Configure restricted CORS, optional judging access, systemd, Caddy, HTTPS, and AWS EC2 deployment
- Build, test, inspect logs, and verify the complete hosted application

The project creator made the product, teaching, interface, and architecture decisions. Codex accelerated implementation and acted as the primary coding, debugging, and deployment partner.

## Run locally

### Requirements

- Python 3.11 or newer
- An OpenAI API key

### Setup

The virtual environment can live outside the repository so it is never committed.

```powershell
git clone https://github.com/at-src/chalk-backend.git
python -m venv C:\venvs\chalk-backend
C:\venvs\chalk-backend\Scripts\Activate.ps1
cd chalk-backend
pip install -e .
Copy-Item .env.example .env
```

Edit `.env` and set:

```dotenv
OPENAI_API_KEY=your_openai_api_key
```

Then start the API:

```powershell
uvicorn app.main:app --reload
```

Open [http://localhost:8000/health](http://localhost:8000/health) to verify the service. The frontend can then run at `http://localhost:5173`.

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `OPENAI_API_KEY` | Required | Server-side OpenAI credential |
| `CHALK_DATABASE_URL` | Local SQLite file | Optional SQLAlchemy database URL |
| `CHALK_ALLOWED_ORIGINS` | Local Vite origins | Comma-separated frontend origins |
| `CHALK_DEMO_ACCESS_CODE` | Empty | Enables API access protection for a public judging deployment |
| `CHALK_PLANNER_MODEL` | `gpt-5.6-terra` | Lesson planning and structured teaching model |
| `CHALK_REASONING_EFFORT` | `medium` | GPT-5.6 reasoning effort |
| `CHALK_REALTIME_MODEL` | `gpt-realtime-2.1-mini` | Realtime voice model |
| `CHALK_TTS_MODEL` | `gpt-4o-mini-tts` | Speech synthesis model |
| `CHALK_TTS_VOICE` | `marin` | Teaching voice |

`.env`, SQLite data, uploads, generated audio, and server logs are ignored by Git. Secrets are never bundled into the browser.

## Important endpoints

| Endpoint | Purpose |
| --- | --- |
| `GET /health` | Service health check |
| `POST /api/v1/realtime/offer` | Exchanges a browser WebRTC offer with OpenAI Realtime |
| `POST /api/v1/profiles` | Creates or reopens a learner profile |
| `GET /api/v1/lessons?profile_id={id}` | Lists persistent lesson history |
| `POST /api/v1/lessons/{id}/inputs` | Saves finalized text or voice input |
| `POST /api/v1/lessons/{id}/attachments` | Stores image attachments for the next turn |
| `POST /api/v1/lessons/{id}/turns/stream` | Streams the GPT-5.6 teaching turn as server-sent events |

Up to six JPEG, PNG, WebP, or GIF attachments can be supplied per learner turn, with a maximum size of 10 MB each.

## Persistence

The default database is `data/chalk.db`. Uploaded images are stored under `data/uploads/`, and generated narration is stored under `data/audio/`. These locations survive application restarts when the `data` directory is kept on persistent storage.

No sample data is required. Chalk creates profiles and lessons through the API as they are used.

## Production deployment

The `deploy/` directory contains the systemd service and Caddy configuration used by the judging demo.

Recommended production flow:

1. Clone the repository to `/opt/chalk-backend`.
2. Create `/opt/chalk-backend/.venv` and install the package.
3. Create `.env` separately with the API key, allowed frontend origin, and optional access code.
4. Keep `data/` on persistent disk storage.
5. Enable `deploy/chalk-api.service`.
6. Use Caddy to terminate HTTPS and proxy to Uvicorn on `127.0.0.1:8000`.
7. Expose only ports 80 and 443 publicly.

## License

MIT. See `LICENSE`.
