"""Portable SQLite snapshots of tracker rows, with no authentication tables."""

from contextlib import closing
from datetime import datetime
from hashlib import sha256
from pathlib import Path
import sqlite3

from sqlalchemy import text

from auth import DEFAULT_ACTIVITIES
from activity_icons import valid_activity_icon
from models import ColorMap, Countdown, Log, TimerSession, TrackerImport, User, db, next_timer_id


TRACKER_TABLES = {
    ColorMap: ("id", "color", "hex_code", "activity", "is_gradient", "icon"),
    Log: ("id", "color", "activity", "duration", "timestamp"),
    TimerSession: ("id", "color", "activity", "start_time"),
    Countdown: ("id", "token", "color", "activity", "start_time", "end_time"),
}
DATETIME_COLUMNS = {"timestamp", "start_time", "end_time"}


def snapshot_fields(snapshot, model, columns):
    if model is ColorMap and "icon" not in {row[1] for row in snapshot.execute("PRAGMA table_info(color_maps)")}:
        return ", ".join("NULL AS icon" if name == "icon" else name for name in columns)
    return ", ".join(columns)


def export_tracker(owner_id):
    with closing(sqlite3.connect(":memory:")) as snapshot:
        for model, columns in TRACKER_TABLES.items():
            types = {"id": "INTEGER PRIMARY KEY", "duration": "INTEGER", "is_gradient": "INTEGER"}
            definitions = ", ".join(f"{name} {types.get(name, 'TEXT')}" for name in columns)
            table = model.__tablename__
            snapshot.execute(f"CREATE TABLE {table} ({definitions})")
            records = model.query.filter_by(owner_id=owner_id).order_by(model.id)
            values = (
                tuple(value.isoformat(sep=" ") if isinstance(value, datetime) else value for value in
                      (getattr(row, name) for name in columns))
                for row in records
            )
            parameters = ", ".join("?" for _ in columns)
            snapshot.executemany(f"INSERT INTO {table} VALUES ({parameters})", values)
        snapshot.commit()
        return snapshot.serialize()


def import_tracker(path, email):
    source = Path(path).resolve(strict=True)
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro&immutable=1", uri=True)) as snapshot:
        if snapshot.execute("PRAGMA integrity_check").fetchone() != ("ok",):
            raise ValueError("The SQLite snapshot failed its integrity check.")
        snapshot.row_factory = sqlite3.Row
        tables = {row[0] for row in snapshot.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"logs", "color_maps", "timer_sessions"}.issubset(tables):
            raise ValueError("The snapshot is missing tracker tables.")
        source_rows = {
            model: [dict(row) for row in snapshot.execute(f"SELECT {snapshot_fields(snapshot, model, columns)} FROM {model.__tablename__}")]
            if model.__tablename__ in tables else []
            for model, columns in TRACKER_TABLES.items()
        }
    fingerprint = sha256(source.read_bytes()).hexdigest()
    if len(source_rows[TimerSession]) + len(source_rows[Countdown]) > 1:
        raise ValueError("The snapshot contains more than one active timer.")
    if db.engine.dialect.name == "postgresql":
        db.session.execute(text("LOCK TABLE logs IN SHARE ROW EXCLUSIVE MODE"))
    else:
        db.session.execute(text("BEGIN IMMEDIATE"))
    owner = User.query.filter_by(email=email.strip().lower(), verified=True).first()
    if not owner:
        raise ValueError("Register and verify the destination account first.")
    previous = TrackerImport.query.filter(
        db.or_(TrackerImport.owner_id == owner.id, TrackerImport.source_digest == fingerprint)
    ).first()
    if previous:
        if previous.owner_id == owner.id and previous.source_digest == fingerprint:
            db.session.rollback()
            return None
        raise ValueError("This account or snapshot has already been imported.")
    colors = ColorMap.query.filter_by(owner_id=owner.id)
    existing = {(r.color, r.hex_code, r.activity) for r in colors if not r.is_gradient}
    if Log.query.filter_by(owner_id=owner.id).first() or existing != set(DEFAULT_ACTIVITIES) or colors.count() != len(DEFAULT_ACTIVITIES):
        raise ValueError("Import requires a new verified account with only its default activities.")
    if TimerSession.query.filter_by(owner_id=owner.id).first() or Countdown.query.filter_by(owner_id=owner.id).first():
        raise ValueError("Stop the active destination timer before importing.")
    colors.delete()
    for model, rows in source_rows.items():
        for row in rows:
            row.pop("id")
            for column in DATETIME_COLUMNS.intersection(row):
                timestamp = datetime.fromisoformat(row[column])
                if timestamp.tzinfo is not None:
                    raise ValueError("Expected a UTC SQLite timestamp without a timezone suffix.")
                row[column] = timestamp
            if model is ColorMap:
                row["is_gradient"] = bool(row["is_gradient"])
                if not valid_activity_icon(row["icon"]):
                    raise ValueError("The snapshot contains an invalid activity icon.")
            if model in (TimerSession, Countdown):
                row["id"] = next_timer_id(model)
            db.session.add(model(owner_id=owner.id, **row))
    db.session.add(TrackerImport(source_digest=fingerprint, owner_id=owner.id))
    db.session.commit()
    return {model.__tablename__: len(rows) for model, rows in source_rows.items()}
