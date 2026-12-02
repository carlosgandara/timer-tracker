# Timer Tracker

Timer Tracker is a web app for recording how you spend your time. Give each activity a color, tap that color to start tracking, and review your time on a weekly dashboard. You can count up with the Stopwatch, count down with the Timer, or fill in a period you forgot to track.

[Open Timer Tracker](https://timer-tracker-production.up.railway.app/)

## Track an activity

### Stopwatch

The home page opens in Stopwatch mode. Under **Tap a Color to Start**, select an activity such as Work, Exercise, or Sleep. The Stopwatch starts immediately and displays elapsed seconds. Press **Stop** to save the time to the Dashboard.

For example, tap **Work** when you sit down to focus. If you stop 36 minutes later, the Dashboard shows the time you started, the time you stopped, and **36m**.

### Countdown Timer

Use the small **Timer** button below the heading. The same activity colors stay available.

1. Tap an activity color.
2. Swipe the slider to set a duration from **1 to 60 minutes**. Release after dragging to start. You can also set the slider with the keyboard and select **Start**.
3. Watch the remaining time count down. At zero, the open page plays a short chime when browser audio is enabled, and the app saves the session.

Use **Stop & Save** to finish early and record only the elapsed time. Use **Back to Stopwatch** to switch modes when a timer is inactive. An active timer can resume after a reload. If you close the page during a countdown, the app records the completed session on the next relevant visit, using the planned end time. A closed page cannot play the chime.

## Review and correct your week

Open **Dashboard** to see a Monday–Sunday view. Select a week and year to review earlier records. Entries show the start time, end time, activity, and duration. Each day has a total, and the weekly summary shows the time spent on each activity and the overall total.

A timer running from **Wednesday 11:00 PM to Thursday 1:00 AM** appears as one hour on Wednesday and one hour on Thursday. Both portions belong to the same saved log. Clicking the small **×** beside either portion and confirming removes that entire log and recalculates the totals.

The dashboard uses the browser's current UTC offset. Historical dates whose daylight-saving offset differs can display shifted times.

### Add time you forgot to track

Click the small **+** beside a date with an open time slot. The inline form preselects a gap and fills in its **Start time** and **End time**. Choose another open slot if available, or edit either time to record part of the selected gap.

For example, if Tuesday is free from **12:00 AM to 3:00 AM**, enter **12:30 AM to 1:45 AM**, select **Sleep** from your saved activities, and click **Add**. The dashboard adds a **75-minute** entry. The app checks that the times fit within the selected gap and do not overlap an existing entry. Fully booked dates and dates with no elapsed open time have no **+**.

## Manage activities

Use **Settings** to add or edit activity names and colors. The same saved activities appear on the Stopwatch and Timer grids and in the Dashboard's **+** form. A fresh development database starts with Work, Rest, Exercise, Social, Creative, Meal, Neutral, and Sleep.

## Run locally

The app uses Flask, SQLAlchemy, and SQLite by default. Python **3.12** is the repository's configured version.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python app.py
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000). With no database override, a local run uses `colors.db` in the project directory. Local environment variables can be placed in an ignored `.env` file. For PostgreSQL, install dependencies from `requirements-postgres.txt` and configure a PostgreSQL `DATABASE_URL`.

## Production storage and deployment

Use the same database contract on any host. Set `DATABASE_URL` to an existing SQLite database on persistent storage or to PostgreSQL. Set `REQUIRE_EXISTING_DATABASE=1` to fail startup when the existing database is missing, unreadable, or lacks the core tables. Provision or restore the database before enabling the guard.

The current Railway deployment uses a volume mounted at `/data` and the service variable `DATABASE_URL=sqlite:////data/colors.db`. Railway supplies its saved service variables when it deploys from GitHub. The local `.env` and database files stay outside new Git commits. `railway.toml` starts Gunicorn on the port Railway provides.

Before a deployment, verify the app points to the existing persistent database and record known activities and logs. After deployment, check that the updated page is live and those records are still visible. Take and verify a backup before switching database paths, mounting replacement storage, or restoring data. See [AGENTS.md](AGENTS.md) for the full deployment safeguards.

## What changed

- Added dashboard start and end times, split overnight sessions across calendar days, and added a remove button for each saved log.
- Preserved the original tap-to-start Stopwatch as the default and added a separate swipe-to-set countdown with a chime and automatic save.
- Added the inline **+** form for missing entries, with gap selection, editable times, and validation against overlapping logs.
- Moved the Railway setup to persistent SQLite storage and added a portable startup guard. An earlier deploy used temporary container storage and opened a fresh database with default activities. Subsequent deploys were checked against the visible activities and log IDs before and after release.
