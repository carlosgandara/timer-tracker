import hmac, os, sqlite3, tempfile
from flask import Flask, render_template, request, jsonify, redirect, url_for, flash, send_file, abort, after_this_request
from config import Config
from models import db, Log, ColorMap, TimerSession, Countdown
from pathlib import Path
from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError
from uuid import uuid4
from datetime import datetime, timedelta
from collections import defaultdict

app = Flask(__name__)
app.config.from_object(Config)

db.init_app(app)

with app.app_context():
    require_existing_database = app.config["REQUIRE_EXISTING_DATABASE"]
    if require_existing_database:
        if not app.config["DATABASE_URL"]:
            raise RuntimeError("DATABASE_URL is required when REQUIRE_EXISTING_DATABASE=1.")
        database_url = db.engine.url
        if database_url.get_backend_name() == "sqlite":
            if not database_url.database or not Path(database_url.database).is_file():
                raise RuntimeError("The configured SQLite database file is missing.")
        try:
            existing_tables = set(inspect(db.engine).get_table_names())
        except SQLAlchemyError:
            raise RuntimeError("The configured database could not be opened.") from None
        required_tables = {Log.__tablename__, ColorMap.__tablename__, TimerSession.__tablename__}
        if not required_tables.issubset(existing_tables):
            raise RuntimeError("The configured database is missing Timer Tracker tables.")

    db.create_all()
    if not require_existing_database and ColorMap.query.count() == 0:
        defaults = [
            ("blue", "#4f8cf7", "Work", False),
            ("green", "#38a169", "Rest", False),
            ("red", "#e53e3e", "Exercise", False),
            ("yellow", "#ecc94b", "Social", False),
            ("purple", "#9f7aea", "Creative", False),
            ("orange", "#ed8936", "Meal", False),
            ("white", "#e2e8f0", "Neutral", False),
            ("black", "#2d3748", "Sleep", False),
        ]
        for color, hex_code, activity, is_gradient in defaults:
            db.session.add(ColorMap(
                color=color,
                hex_code=hex_code,
                activity=activity,
                is_gradient=is_gradient
            ))
        db.session.commit()

# ---------- Routes ----------

@app.route("/")
def index():
    colors = ColorMap.query.all()
    return render_template("index.html", colors=colors)

@app.route("/log", methods=["POST"])
def log():
    data = request.get_json()
    color = data.get("color")
    duration = data.get("duration")

    if not color or type(duration) is not int or duration < 0:
        return jsonify({"error": "Missing color or duration"}), 400

    lock_activity_writes()
    end = datetime.utcnow().replace(microsecond=0)
    try:
        start = end - timedelta(seconds=duration)
    except OverflowError:
        return jsonify({"error": "Invalid duration."}), 400
    if overlaps_saved_log(start, end) or overlaps_active_timer(start, end):
        return jsonify({"error": "Another activity already covers this time."}), 409

    color_map = ColorMap.query.filter_by(color=color).first()
    activity = color_map.activity if color_map else color

    log_entry = Log(color=color, activity=activity, duration=duration, timestamp=end)
    db.session.add(log_entry)
    db.session.commit()

    return jsonify({"success": True, "log_id": log_entry.id})


def log_bounds(log):
    end = log.timestamp.replace(microsecond=0)
    return end - timedelta(seconds=max(0, log.duration)), end


def lock_activity_writes():
    # Serialize interval checks with writes across requests and workers.
    backend = db.engine.url.get_backend_name()
    if backend == "sqlite":
        db.session.execute(text("BEGIN IMMEDIATE"))
    elif backend == "postgresql":
        db.session.execute(text("LOCK TABLE logs IN SHARE ROW EXCLUSIVE MODE"))


def overlaps_saved_log(start, end):
    if start >= end:
        return False
    logs = Log.query.filter(Log.timestamp > start, Log.duration > 0)
    return any(
        log_start < end and log_end > start
        for log_start, log_end in map(log_bounds, logs)
    )


def overlaps_active_timer(start, end):
    stopwatch = TimerSession.query.first()
    countdown = Countdown.query.first()
    return bool(
        (stopwatch and end > stopwatch.start_time.replace(microsecond=0))
        or (countdown and start < countdown.end_time.replace(microsecond=0)
            and end > countdown.start_time.replace(microsecond=0))
    )


def available_gaps(day, logs, now):
    end_of_day = min(day + timedelta(days=1), now.replace(second=0, microsecond=0))
    cursor = day
    gaps = []
    for log in logs:
        if log["duration"] <= 0:
            continue
        start = min(log["timestamp"].replace(second=0), end_of_day)
        if start - cursor >= timedelta(minutes=1):
            gaps.append((cursor, start))
        occupied_until = log["timestamp"] + timedelta(seconds=log["duration"])
        next_minute = (occupied_until + timedelta(seconds=59)).replace(second=0)
        cursor = max(cursor, next_minute)
    if end_of_day - cursor >= timedelta(minutes=1):
        gaps.append((cursor, end_of_day))
    return gaps


@app.route("/dashboard")
def dashboard():
    offset_minutes = request.args.get("offset", 0, type=int)
    if not -1440 < offset_minutes < 1440:
        offset_minutes = 0
    offset_delta = timedelta(minutes=offset_minutes)
    week_param = request.args.get("week")
    year_param = request.args.get("year")

    now_utc = datetime.utcnow()
    now_local = now_utc - offset_delta
    current_year, current_week, _ = now_local.isocalendar()

    try:
        selected_week = int(week_param) if week_param else current_week
        selected_year = int(year_param) if year_param else current_year
        monday_local = datetime.fromisocalendar(selected_year, selected_week, 1)
        next_monday_local = monday_local + timedelta(days=7)
        monday_utc = monday_local + offset_delta
    except (ValueError, OverflowError):
        selected_year, selected_week = current_year, current_week
        monday_local = datetime.fromisocalendar(selected_year, selected_week, 1)
        next_monday_local = monday_local + timedelta(days=7)
        monday_utc = monday_local + offset_delta

    # Logs can end after this week and still contribute time to it.
    logs = Log.query.filter(Log.timestamp >= monday_utc).order_by(Log.timestamp.asc()).all()

    days_data = {}
    for i in range(7):
        day = monday_local + timedelta(days=i)
        day_str = day.strftime("%Y-%m-%d")
        days_data[day_str] = {
            "date": day.strftime("%A, %B %d"),
            "midnight": day,
            "logs": []
        }

    summary = defaultdict(int)
    color_maps = {color_map.color: color_map for color_map in ColorMap.query.all()}
    for log in logs:
        start_utc, end_utc = log_bounds(log)
        start, end = start_utc - offset_delta, end_utc - offset_delta
        segment_start = max(start, monday_local)
        visible_end = min(end, next_monday_local)
        color_map = color_maps.get(log.color)
        segments = []
        if log.duration <= 0 and monday_local <= end < next_monday_local:
            segments.append((end, log.duration))
        while segment_start < visible_end:
            midnight = datetime.combine(segment_start.date() + timedelta(days=1), datetime.min.time())
            segment_end = min(midnight, visible_end)
            segments.append((segment_start, int((segment_end - segment_start).total_seconds())))
            segment_start = segment_end
        for timestamp, seconds in segments:
            days_data[timestamp.date().isoformat()]["logs"].append({
                "id": log.id,
                "timestamp": timestamp,
                "time": timestamp.strftime("%I:%M %p"),
                "end_time": (timestamp + timedelta(seconds=max(seconds, 0))).strftime("%I:%M %p"),
                "hex_code": color_map.hex_code if color_map else "#cccccc",
                "activity": log.activity or log.color,
                "duration": seconds,
                "duration_min": round(seconds / 60, 1),
            })
            summary[log.color] += seconds

    for day in days_data.values():
        day["logs"].sort(key=lambda log: log["timestamp"])
        total_minutes = sum(log["duration"] for log in day["logs"]) / 60
        day["total"] = round(total_minutes, 1)
        day["total_hours"], day["remaining_minutes"] = divmod(round(total_minutes), 60)
        day["gaps"] = available_gaps(day["midnight"], day["logs"], now_local)

    summary_list = []
    total_seconds = sum(summary.values())
    for color, seconds in sorted(summary.items(), key=lambda x: x[1], reverse=True):
        color_map = color_maps.get(color)
        activity = color_map.activity if color_map else color
        hex_code = color_map.hex_code if color_map else color

        minutes = round(seconds / 60)
        hours = round(minutes / 60, 1)
        display = f"{hours}h" if hours >= 1 else f"{minutes}m"
        percentage = round((seconds / total_seconds) * 100) if total_seconds > 0 else 0
        summary_list.append({
            "color": color,
            "activity": activity,
            "hex_code": hex_code,
            "display": display,
            "percentage": percentage,
            "minutes": minutes,
        })

    total_hours = round(total_seconds / 3600, 1) if total_seconds > 0 else 0
    years = list(range(selected_year - 2, selected_year + 3))

    return render_template(
        "dashboard.html",
        days=days_data,
        activities=sorted(color_maps.values(), key=lambda item: item.activity.casefold()),
        gap_error=request.args.get("gap_error") == "1",
        summary=summary_list,
        total_hours=total_hours,
        selected_week=selected_week,
        selected_year=selected_year,
        years=years,
        offset=offset_minutes
    )

@app.post("/dashboard/logs/add")
def add_dashboard_log():
    offset = request.args.get("offset", 0, type=int)
    try:
        date = datetime.fromisoformat(request.form["date"])
        day = datetime.combine(date.date(), datetime.min.time())
        start_text, end_text = request.form["gap"].split("/")
        gap_start = datetime.fromisoformat(start_text)
        gap_end = datetime.fromisoformat(end_text)
        start = datetime.combine(day, datetime.strptime(request.form["start_time"], "%H:%M").time())
        end = datetime.combine(day, datetime.strptime(request.form["end_time"], "%H:%M").time())
        next_day = day + timedelta(days=1)
        if end == day and gap_end == next_day:
            end = next_day
        offset_delta = timedelta(minutes=offset)
        if not -1440 < offset < 1440 or not day <= gap_start <= start < end <= gap_end <= next_day:
            raise ValueError
        start_utc, end_utc = start + offset_delta, end + offset_delta
        if end_utc > datetime.utcnow() or end_utc - start_utc < timedelta(minutes=1):
            raise ValueError
    except (KeyError, ValueError, TypeError, OverflowError):
        return redirect(url_for("dashboard", gap_error=1), code=303)

    year, week, _ = day.isocalendar()
    target = {"year": year, "week": week, "offset": offset}
    lock_activity_writes()
    activity = ColorMap.query.filter_by(color=request.form.get("color")).first()
    if not activity or overlaps_saved_log(start_utc, end_utc) or overlaps_active_timer(start_utc, end_utc):
        return redirect(url_for("dashboard", **target, gap_error=1), code=303)

    db.session.add(Log(
        color=activity.color,
        activity=activity.activity,
        duration=int((end_utc - start_utc).total_seconds()),
        timestamp=end_utc,
    ))
    db.session.commit()
    return redirect(url_for("dashboard", **target), code=303)


@app.post("/dashboard/logs/<int:log_id>/delete")
def delete_dashboard_log(log_id):
    Log.query.filter_by(id=log_id).delete()
    db.session.commit()
    return redirect(url_for(
        "dashboard",
        week=request.args.get("week", type=int),
        year=request.args.get("year", type=int),
        offset=request.args.get("offset", type=int),
    ), code=303)


@app.route("/settings", methods=["GET", "POST"])
def settings():
    if request.method == "POST":
        action = request.form.get("action")
        
        if action == "add":
            color = request.form.get("color")
            hex_code = request.form.get("hex_code")
            activity = request.form.get("activity")
            is_gradient = request.form.get("is_gradient") == "on"
            
            if color and hex_code and activity:
                existing_activity = ColorMap.query.filter_by(activity=activity).first()
                if existing_activity:
                    flash(f'❌ "{activity}" already exists. Please choose a different name.', "error")
                    return redirect(url_for("settings"))
                
                existing_color = ColorMap.query.filter_by(color=color).first()
                if not existing_color:
                    new_color = ColorMap(
                        color=color,
                        hex_code=hex_code,
                        activity=activity,
                        is_gradient=is_gradient
                    )
                    db.session.add(new_color)
                    db.session.commit()
                    flash(f'✅ "{activity}" added successfully!', "success")
                else:
                    flash(f'❌ Color "{color}" already exists. Please choose a different name.', "error")
        
        elif action == "edit":
            color_id = request.form.get("color_id")
            activity = request.form.get("activity")
            hex_code = request.form.get("hex_code")
            is_gradient = request.form.get("is_gradient") == "on"
            
            color_map = ColorMap.query.get(color_id)
            if color_map:
                existing = ColorMap.query.filter(
                    ColorMap.activity == activity,
                    ColorMap.id != color_id
                ).first()
                if existing:
                    flash(f'❌ "{activity}" already exists. Please choose a different name.', "error")
                    return redirect(url_for("settings"))
                
                color_map.activity = activity
                color_map.hex_code = hex_code
                color_map.is_gradient = is_gradient
                db.session.commit()
                flash(f'✅ "{activity}" updated successfully!', "success")
        
        elif action == "delete":
            color_id = request.form.get("color_id")
            color_map = ColorMap.query.get(color_id)
            if color_map:
                activity_name = color_map.activity
                db.session.delete(color_map)
                db.session.commit()
                flash(f'✅ "{activity_name}" deleted successfully.', "success")
        
        return redirect(url_for("settings"))
    
    colors = ColorMap.query.order_by(ColorMap.id).all()
    return render_template("settings.html", colors=colors)

@app.route("/backup")
def backup():
    """Download a consistent copy of the SQLite database. Needs ?token=$BACKUP_TOKEN."""
    expected = os.getenv("BACKUP_TOKEN")
    if not expected or not hmac.compare_digest(request.args.get("token", ""), expected):
        abort(404)
    database = db.engine.url.database
    if db.engine.url.get_backend_name() != "sqlite" or not database or not Path(database).is_file():
        abort(404)
    fd, tmp_path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    source = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
    dest = sqlite3.connect(tmp_path)
    try:
        source.backup(dest)
    finally:
        dest.close()
        source.close()

    @after_this_request
    def cleanup(response):
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        return response

    return send_file(tmp_path, as_attachment=True, download_name="colors.db")


@app.route("/api/logs/<date>")
def get_logs_by_date(date):
    try:
        target_date = datetime.strptime(date, "%Y-%m-%d").date()
        next_day = target_date + timedelta(days=1)
        logs = Log.query.filter(
            Log.timestamp >= target_date,
            Log.timestamp < next_day
        ).order_by(Log.timestamp.asc()).all()
        data = []
        for log in logs:
            data.append({
                "time": log.timestamp.strftime("%I:%M %p"),
                "color": log.color,
                "activity": log.activity,
                "duration_min": round(log.duration / 60, 1),
                "duration_seconds": log.duration,
            })
        return jsonify(data)
    except ValueError:
        return jsonify({"error": "Invalid date format"}), 400

# ========== PERSISTENT TIMER ROUTES ==========

def finish_countdown(countdown, now):
    start = countdown.start_time.replace(microsecond=0)
    end = min(now, countdown.end_time).replace(microsecond=0)
    if overlaps_saved_log(start, end):
        return False
    db.session.add(Log(
        color=countdown.color, activity=countdown.activity,
        duration=max(0, int((end - start).total_seconds())), timestamp=end,
    ))
    db.session.delete(countdown)
    return True


@app.before_request
def save_expired_countdown():
    if request.endpoint in {"index", "dashboard", "active_timer", "get_logs_by_date"}:
        now = datetime.utcnow()
        expired = Countdown.query.filter(Countdown.end_time <= now)
        if expired.first():
            db.session.rollback()
            lock_activity_writes()
            countdown = expired.first()
            if countdown and finish_countdown(countdown, now):
                db.session.commit()
            else:
                db.session.rollback()


def countdown_status(countdown):
    return {
        "active": True,
        "token": countdown.token,
        "color": countdown.color,
        "activity": countdown.activity,
        "duration_seconds": (countdown.end_time - countdown.start_time).total_seconds(),
        "remaining_seconds": max(0, (countdown.end_time - datetime.utcnow()).total_seconds()),
    }


@app.route("/start", methods=["POST"])
def start_timer():
    """Start a timer session – saves to database."""
    data = request.get_json()
    color = data.get("color")
    
    if not color:
        return jsonify({"error": "Missing color"}), 400

    lock_activity_writes()
    now = datetime.utcnow()
    countdown = Countdown.query.first()
    if countdown:
        if countdown.end_time > now or not finish_countdown(countdown, now):
            return jsonify({"error": "A countdown is already running or waiting to be saved."}), 409
        db.session.flush()
    if TimerSession.query.first():
        return jsonify({"error": "A stopwatch is already running."}), 409
    
    color_map = ColorMap.query.filter_by(color=color).first()
    activity = color_map.activity if color_map else color

    if "minutes" in data:
        minutes = data["minutes"]
        if type(minutes) is not int or not 1 <= minutes <= 60 or not color_map:
            return jsonify({"error": "Choose an activity and a duration from 1 to 60 minutes."}), 400
        countdown = Countdown(
            id=1, token=uuid4().hex, color=color, activity=activity,
            start_time=now, end_time=now + timedelta(minutes=minutes),
        )
        db.session.add(countdown)
        db.session.commit()
        return jsonify(countdown_status(countdown))

    # Create new session
    session = TimerSession(color=color, activity=activity)
    db.session.add(session)
    db.session.commit()

    return jsonify({
        "success": True,
        "start_time": session.start_time.isoformat(),
        "color": session.color,
        "activity": session.activity
    })

@app.route("/stop", methods=["POST"])
def stop_timer():
    """Stop the timer – saves the log and deletes the session."""
    data = request.get_json()
    lock_activity_writes()
    if "token" in data:
        token = data["token"]
        if not isinstance(token, str) or len(token) != 32:
            return jsonify({"error": "Invalid countdown token."}), 400
        countdown = Countdown.query.filter_by(token=token).first()
        if countdown:
            if not finish_countdown(countdown, datetime.utcnow()):
                return jsonify({"error": "Another activity already covers this time."}), 409
            db.session.commit()
        return jsonify({"success": True})

    color = data.get("color")
    session = TimerSession.query.first()
    if not session or session.color != color or (
        "start_time" in data and data["start_time"] != session.start_time.isoformat()
    ):
        return jsonify({"error": "This stopwatch is no longer active."}), 409
    start = session.start_time.replace(microsecond=0)
    end = datetime.utcnow().replace(microsecond=0)
    if overlaps_saved_log(start, end):
        return jsonify({"error": "Another activity already covers this time."}), 409
    log_entry = Log(
        color=session.color, activity=session.activity, timestamp=end,
        duration=max(0, int((end - start).total_seconds())),
    )
    db.session.add(log_entry)
    db.session.delete(session)
    db.session.commit()

    return jsonify({"success": True, "log_id": log_entry.id})

@app.route("/active-timer")
def active_timer():
    """Check if there's an active timer session."""
    countdown = Countdown.query.first()
    if countdown:
        return jsonify(countdown_status(countdown))
    session = TimerSession.query.first()
    if session:
        elapsed = (datetime.utcnow() - session.start_time).total_seconds()
        return jsonify({
            "active": True,
            "color": session.color,
            "activity": session.activity,
            "start_time": session.start_time.isoformat(),
            "elapsed_seconds": elapsed
        })
    return jsonify({"active": False})

if __name__ == "__main__":
    app.run(debug=True, port=5000)
