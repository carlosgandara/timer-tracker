# Happi Rabbit external services

This inventory records the services used by production and how each can be moved. Credential names appear below. Keep their values in the deployment environment or the provider's secret storage.

| Service | Role | Current controls | How to replace it |
| --- | --- | --- | --- |
| Railway | Runs the Flask app and builds the browser assets with Docker. | `Dockerfile`, `railway.toml`, `PORT`, `BASE_URL`, `COOKIE_SECURE`. | Build the same container on a Linux VPS or another host. Bind Gunicorn to the host's port, serve the app over HTTPS, and point `/health` at the new deployment for its health check. Keep the existing database, auth provider, and mail provider during the move. |
| Neon PostgreSQL | Stores tracker profiles, activities, logs, timers, and application account records. | `DATABASE_URL`, `REQUIRE_EXISTING_DATABASE=1` in production. Leave `INITIALIZE_DATABASE` unset or `0` during routine deploys. | Restore a full PostgreSQL backup into a compatible PostgreSQL server, including one on a VPS. Keep the production startup guard enabled. |
| Neon Auth | Handles Google sessions. Happi Rabbit maps those managed identities to tracker profiles. | `NEON_AUTH_LINKING=1` enables Google signup and sign-in. Omit it or set it to `0` to disable those entry points. `NEON_AUTH_BASE_URL` points to the configured Auth endpoint. | Keep Neon Auth when moving the web server or tracker database. To leave Neon Auth, test the new identity integration and explicitly reconnect existing identities to their tracker profiles before switching users. Keep user IDs and log ownership intact. |
| Google OAuth | Lets users register and sign in with their Google account through Neon Auth. | The production Google client ID and secret live in Neon. Google Cloud registers Neon's callback URI. Neon trusts the app's HTTPS origin. | If only the app URL changes, update the trusted origin in Neon. If the Auth provider changes, register the replacement provider's callback with Google and test signup and sign-in. Disable the app's Google controls with `NEON_AUTH_LINKING=0` only after checking how affected users will sign in. |
| Brevo | Sends verification and password-reset emails through its HTTPS API. | `BREVO_API_KEY`, `EMAIL_FROM`, and `BASE_URL` for links. The mail sender needs valid Brevo settings. The app has no separate production mail-provider switch yet. | Adapt the mail-sending code to another provider. Test delivery, verification links, and password resets before switching. If continuing with Brevo, check whether the new host's outbound IP needs authorization. |
| GitHub | Stores the source repository. Pushes to `main` trigger Railway production deployments. | Repository deployment connection and the `main` branch. | Configure the replacement host or CI system to deploy a tested repository revision. Disable the old deploy trigger only after the new workflow is verified. |

## Move the web app first

1. Build the same revision on the new host and set up HTTPS. Copy the working application settings securely, including `SECRET_KEY` and `JWT_SECRET_KEY`. Keep the database URL unchanged for this move.
2. Set `BASE_URL` to the intended public URL. If it changes, update the trusted origin in Neon Auth. Check Brevo access from the new host.
3. Test `/health`, regular and Google sign-in, a registration or password-reset email, existing activities and logs, and the timer. Keep Railway available until the new host passes the checks.
4. Switch traffic to the new host. For a hosting rollback, point traffic back to Railway while both deployments still use the same database.

## Move PostgreSQL separately

1. Make and verify a full database backup, then restore it to a compatible PostgreSQL test server. The SQLite file downloaded from the **You** page covers one user's tracker data.
2. Test the app on the copy and compare user, activity, and log records. Before the final copy, pause writes so the destination includes the latest entries.
3. Set the destination `DATABASE_URL`, preserve the existing-database guard, and verify the deployed revision, sign-in, tracker records, and active sessions before reopening writes. Keep the old database available. If the new database has accepted writes and you need to roll back, reconcile those writes before moving traffic back.

Production has run on Railway with Neon PostgreSQL, Neon Auth, Google, and Brevo. A different production VPS, PostgreSQL host, identity provider, or email provider has not been verified in this repository.
