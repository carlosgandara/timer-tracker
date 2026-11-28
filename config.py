import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()  # Must be here
DATABASE_DIRECTORY = Path(
    os.getenv("RAILWAY_VOLUME_MOUNT_PATH") or Path(__file__).resolve().parent
)
LOCAL_DATABASE = DATABASE_DIRECTORY / "colors.db"

class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-key")
    # Use the environment variable, fallback to SQLite only if not set
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL") or f"sqlite:///{LOCAL_DATABASE.as_posix()}"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
