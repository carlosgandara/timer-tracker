# Timer Tracker

Timer Tracker is a web app for recording how you spend your time. Give each activity a color, tap that color to start tracking, and review your time on a weekly dashboard. You can count up with the Stopwatch, count down with the Timer, or fill in a period you forgot to track.

[Open Timer Tracker](https://timer-tracker-production.up.railway.app/)

## Track an activity

Register with your email and password, confirm your address from the verification email, and sign in. Activities, logs, and exports are private to your account.

Each account can run one stopwatch or countdown at a time. Sign in with the same account on another device to see or stop your running timer. Other accounts manage their own timers independently.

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

Use **Settings** to add or edit activity names and colors. The same saved activities appear on the Stopwatch and Timer grids and in the Dashboard's **+** form. A new verified account starts with Work, Rest, Exercise, Social, Creative, Meal, Neutral, and Sleep.

Click **Export Database** to download a SQLite snapshot of your tracker data. The file contains your activities, logs, and active timer state. Account credentials and login sessions are excluded.

## Run locally

The app uses Flask and SQLAlchemy. Python **3.12** is the repository's configured version. Local development can use a new SQLite database. Use a separate PostgreSQL database when rehearsing the production migration.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:INITIALIZE_DATABASE = '1'
$env:COOKIE_SECURE = '0'
$env:BASE_URL = 'http://127.0.0.1:5000'
$env:SECRET_KEY = python -c "import secrets; print(secrets.token_urlsafe(32))"
$env:JWT_SECRET_KEY = python -c "import secrets; print(secrets.token_urlsafe(32))"
python -m flask --app app run
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000). With no database override, local development initializes `accounts.db` in the project directory. Put local secrets in an ignored `.env` file if you need them to persist across runs. For email delivery, set `BREVO_API_KEY` and the Brevo-verified `EMAIL_FROM`. To use PostgreSQL, set `DATABASE_URL` to the database connection string. Clear `INITIALIZE_DATABASE` after setup.

## Production storage and deployment

Run the local account and timer regression test with `python -m unittest discover -s tests -v`. It uses a temporary SQLite database by default. To test PostgreSQL, set `TIMER_TRACKER_TEST_DATABASE_URL` to a new, empty loopback database whose name starts with `timer_tracker_test`. The test uses a mock mail sender and does not send real emails.

Use the same database contract on any host. Set a private PostgreSQL `DATABASE_URL`, independent random `SECRET_KEY` and `JWT_SECRET_KEY` values of at least 32 bytes, the public HTTPS `BASE_URL`, `COOKIE_SECURE=1`, `BREVO_API_KEY`, and a verified `EMAIL_FROM`. Use `/health` for the production health check. After initializing an empty database, set `REQUIRE_EXISTING_DATABASE=1` to fail startup if the database is missing, unreadable, or lacks the account schema.

The previous Railway deployment uses a volume mounted at `/data` and `DATABASE_URL=sqlite:////data/colors.db`. Keep that deployment's database in place until cutover is approved. The authenticated app rejects the old schema at startup. The ignored local `.env` and database files stay outside Git.

If your PostgreSQL database uses a dedicated `timer_tracker` schema, add `options=-csearch_path%3Dtimer_tracker` to the connection URL's query parameters. Keep existing connection parameters. For an empty launch, use the initialized account database and skip the import step.

### Migrate existing tracker records

1. Create a consistent SQLite snapshot using the old app's export and verify it with SQLite's `PRAGMA integrity_check`. Keep the original backup.
2. Initialize an empty destination database. Register and verify the account that will receive the records. Leave that account at its default activities until the import is complete.
3. With the destination database configured in the environment, run:

   ```text
   python -m flask --app app import-tracker PATH_TO_BACKUP --email OWNER_EMAIL
   ```

4. Compare the command's reported table counts, Dashboard entries, and a fresh export against the source. Rerunning the same snapshot for the same account is a no-op. The command rejects a second snapshot for that owner, a destination with existing custom data, or a running destination timer.

Rehearse using a separate test database. At production cutover, pause writes before taking the final SQLite snapshot and keep the previous database intact until verification passes.

Before a deployment, verify the app points to the existing persistent database and record known activities and logs. After deployment, check that the updated page is live and those records are still visible. Take and verify a backup before switching database paths, mounting replacement storage, or restoring data. See [AGENTS.md](AGENTS.md) for the full deployment safeguards.

## Account closure requests

Monitor the privacy inbox published on the site. Verify requests through the registered email address. Tell the requester how to export their records before closure. Aim to complete verified requests within 30 days. Check for applicable legal holds, security incidents, or disputes before deleting.

With the existing production database configured, use `python -m flask --app app close-account OWNER_EMAIL` only after verifying the request and the exact account. The CLI asks for confirmation and removes the account and its associated live records in one transaction. Confirm completion to the requester. Keep a restricted record of the minimum information needed to replay completed deletions if a recoverable backup is restored. Reapply those deletions before exposing restored data to users. Remove the record when the applicable recovery copies expire, unless continued retention is required.

## What changed

- Added dashboard start and end times, split overnight sessions across calendar days, and added a remove button for each saved log.
- Preserved the original tap-to-start Stopwatch as the default and added a separate swipe-to-set countdown with a chime and automatic save.
- Added the inline **+** form for missing entries, with gap selection, editable times, and validation against overlapping logs.
- Moved the Railway setup to persistent SQLite storage and added a portable startup guard. An earlier deploy used temporary container storage and opened a fresh database with default activities. Subsequent deploys were checked against the visible activities and log IDs before and after release.
