from flask_sqlalchemy import SQLAlchemy
from datetime import datetime

db = SQLAlchemy()

class User(db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(254), nullable=False, unique=True)
    password_hash = db.Column(db.String(128), nullable=False)
    verified = db.Column(db.Boolean, nullable=False, default=False)


class NeonIdentity(db.Model):
    __tablename__ = "neon_identities"
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), primary_key=True)
    issuer = db.Column(db.String(512), nullable=False)
    subject = db.Column(db.String(128), nullable=False)
    __table_args__ = (db.UniqueConstraint("issuer", "subject"),)


class PolicyAcceptance(db.Model):
    __tablename__ = "policy_acceptances"
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), primary_key=True)
    terms_version = db.Column(db.String(32), primary_key=True)
    privacy_version = db.Column(db.String(32), primary_key=True)
    accepted_at = db.Column(db.DateTime, nullable=False)


class AccountToken(db.Model):
    __tablename__ = "account_tokens"
    digest = db.Column(db.String(64), primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    purpose = db.Column(db.String(10), nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)


class LoginSession(db.Model):
    __tablename__ = "login_sessions"
    id = db.Column(db.String(32), primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    refresh_digest = db.Column(db.String(64), nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)


class AuthAttempt(db.Model):
    __tablename__ = "auth_attempts"
    key = db.Column(db.String(64), primary_key=True)
    window = db.Column(db.Integer, nullable=False)
    count = db.Column(db.Integer, nullable=False)


class Log(db.Model):
    __tablename__ = "logs"
    __table_args__ = (db.Index("ix_logs_owner_timestamp", "owner_id", "timestamp"),)
    id = db.Column(db.Integer, primary_key=True)
    owner_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    color = db.Column(db.String(20), nullable=False)
    activity = db.Column(db.String(50), nullable=True)
    duration = db.Column(db.Integer, nullable=False)  # seconds
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)

class ColorMap(db.Model):
    __tablename__ = "color_maps"
    __table_args__ = (
        db.UniqueConstraint("owner_id", "color"),
        db.UniqueConstraint("owner_id", "activity"),
    )
    id = db.Column(db.Integer, primary_key=True)
    owner_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    color = db.Column(db.String(20), nullable=False)
    hex_code = db.Column(db.String(50), nullable=False)
    activity = db.Column(db.String(50), nullable=False)
    is_gradient = db.Column(db.Boolean, default=False)
    icon = db.Column(db.String(24), nullable=True)

# ✅ NEW: Persistent Timer Session
class TimerSession(db.Model):
    __tablename__ = "timer_sessions"
    id = db.Column(db.Integer, primary_key=True)
    owner_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    color = db.Column(db.String(20), nullable=False)
    activity = db.Column(db.String(50), nullable=True)
    start_time = db.Column(db.DateTime, default=datetime.utcnow)


class Countdown(db.Model):
    __tablename__ = "countdowns"
    id = db.Column(db.Integer, primary_key=True)
    owner_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    token = db.Column(db.String(32), nullable=False)
    color = db.Column(db.String(20), nullable=False)
    activity = db.Column(db.String(50), nullable=False)
    start_time = db.Column(db.DateTime, nullable=False)
    end_time = db.Column(db.DateTime, nullable=False)


class TrackerImport(db.Model):
    __tablename__ = "tracker_imports"
    source_digest = db.Column(db.String(64), primary_key=True)
    owner_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, unique=True)


def next_timer_id(model):
    # Timer writes hold the activity lock. Allocate past legacy singleton IDs.
    return db.session.scalar(db.select(db.func.coalesce(db.func.max(model.id), 0) + 1))
