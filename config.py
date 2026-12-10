import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()  # Must be here
LOCAL_DATABASE = Path(__file__).resolve().with_name("accounts.db")

class Config:
    SECRET_KEY = os.getenv("SECRET_KEY")
    JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY")
    BASE_URL = os.getenv("BASE_URL", "").rstrip("/")
    BREVO_API_KEY = os.getenv("BREVO_API_KEY")
    EMAIL_FROM = os.getenv("EMAIL_FROM")
    COOKIE_SECURE = os.getenv("COOKIE_SECURE", "1") == "1"
    INITIALIZE_DATABASE = os.getenv("INITIALIZE_DATABASE") == "1"
    DATABASE_URL = os.getenv("DATABASE_URL")
    REQUIRE_EXISTING_DATABASE = os.getenv("REQUIRE_EXISTING_DATABASE") == "1"
    SQLALCHEMY_DATABASE_URI = DATABASE_URL or f"sqlite:///{LOCAL_DATABASE.as_posix()}"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}
