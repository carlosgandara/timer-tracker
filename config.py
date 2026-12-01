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
    DATABASE_URL = os.getenv("DATABASE_URL")
    REQUIRE_EXISTING_DATABASE = os.getenv("REQUIRE_EXISTING_DATABASE") == "1"
    SQLALCHEMY_DATABASE_URI = DATABASE_URL or f"sqlite:///{LOCAL_DATABASE.as_posix()}"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
