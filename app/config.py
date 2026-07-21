from pathlib import Path
import os

API_PREFIX = "/api/v1"
DATABASE_URL = os.getenv("CHALK_DATABASE_URL", f"sqlite:///{Path(__file__).resolve().parents[1] / 'data' / 'chalk.db'}")
