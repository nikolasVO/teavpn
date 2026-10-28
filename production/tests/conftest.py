import os
import sys
from pathlib import Path

os.environ["JWT_SECRET"] = "test-only-signing-key-never-for-production-0000000000"
os.environ["TELEGRAM_BOT_TOKEN"] = "12345:test-only-token"
os.environ["MONGO_URL"] = "mongodb://127.0.0.1:1"
os.environ["DB_NAME"] = "teavpn_test"
os.environ["TEAVPN_TESTING"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))
