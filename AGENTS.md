# Timer Tracker repository instructions

## Protect production data before deploying

- Treat pushes and merges to `main` as production deployments. Railway watches this branch. Review the diff and verify production storage before pushing to it, even for documentation-only changes. If storage cannot be verified, publish the work on a separate branch and report what is missing.
- Confirm the Railway `timer-tracker` service uses either an attached persistent volume containing its existing SQLite database or the existing external database configured through `DATABASE_URL`. Verify the actual database contains the expected tables and existing records. A healthy app, a mount path alone, or the eight default activity buttons do not establish that the existing data is present.
- For ordinary code changes, keep the database connection, volume, and mount path unchanged. Preserve all saved activities, timer logs, and active timer sessions. Do not commit SQLite files, database exports, or credentials to Git, or use a local copy as the production database.
- Before changing the storage configuration, restoring a backup, or migrating records, take a consistent backup of the live database and verify that it is readable. If the backup fails, stop before changing storage or redeploying. Preserve both the source and destination and verify any merge on copies before applying it. Get explicit approval before replacing, deleting, or resetting production data.
- After a deployment, check the deployed revision and verify that known custom activities and recent logs still appear. A successful health check alone is insufficient. If the app shows only defaults, stop further deployments and investigate storage before attempting a rollback.

## How database selection works

`config.py` uses `DATABASE_URL` when set. Otherwise it uses SQLite at `$RAILWAY_VOLUME_MOUNT_PATH/colors.db` when Railway provides a mount path, or `colors.db` in the application directory. A volume mounted at `/data` gives the app `/data/colors.db`. The application-directory fallback is suitable for local development. On Railway it uses the deployment container's ephemeral filesystem.

`app.py` creates missing tables at startup and seeds eight default activities when the activity table is empty. A newly created database can therefore pass the app's health check while the original data is missing. Attaching an empty volume does not copy existing data into it.

## Incident and recovery

After the December 1, 2026 dashboard end-time update, production showed only the defaults. Railway was confirmed to have no attached volume and no `DATABASE_URL`. A backup attempt via Railway file transfer timed out. A recovery was not completed at that time.

If this happens again, record the active Railway deployment and inspect its database settings, volumes, and backups. Check for an accessible copy from the old deployment. A code rollback redeploys an older image and does not recover SQLite writes from an ephemeral container. If no current copy is available, commit `e8bcf21` contains an older `colors.db` snapshot with 16 activities and 12 logs. Treat it as a partial recovery source and keep it out of new commits. It may be missing later Railway-only entries.

- [Railway GitHub autodeploys](https://docs.railway.com/deployments/github-autodeploys)
- [Railway ephemeral storage](https://docs.railway.com/deployments/reference#ephemeral-storage)
- [Railway persistent volumes](https://docs.railway.com/volumes)
- [Railway volume backups](https://docs.railway.com/volumes/backups)
