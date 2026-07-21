from pathlib import Path
import os
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
UPLOADS_DIRECTORY = PROJECT_ROOT / "data" / "uploads"
AUDIO_DIRECTORY = PROJECT_ROOT / "data" / "audio"
load_dotenv(PROJECT_ROOT / ".env")
API_PREFIX = "/api/v1"
DATABASE_URL = os.getenv("CHALK_DATABASE_URL", f"sqlite:///{PROJECT_ROOT / 'data' / 'chalk.db'}")
ALLOWED_ORIGINS = [origin.strip() for origin in os.getenv(
    "CHALK_ALLOWED_ORIGINS",
    "http://localhost:5173,http://127.0.0.1:5173",
).split(",") if origin.strip()]
DEMO_ACCESS_CODE = os.getenv("CHALK_DEMO_ACCESS_CODE")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
CHALK_PLANNER_MODEL = os.getenv("CHALK_PLANNER_MODEL", "gpt-5.6-terra")
CHALK_REASONING_EFFORT = os.getenv("CHALK_REASONING_EFFORT", "medium")
CHALK_REALTIME_MODEL = os.getenv("CHALK_REALTIME_MODEL", "gpt-realtime-2.1-mini")
CHALK_TTS_MODEL = os.getenv("CHALK_TTS_MODEL", "gpt-4o-mini-tts")
CHALK_TTS_VOICE = os.getenv("CHALK_TTS_VOICE", "marin")
