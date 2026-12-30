# earlybird

<img src="static/earlybird.svg" alt="Earlybird logo" width="80" height="80">

Personal newsletter aggregator and podcast generator. Fetches newsletters over IMAP, uses an LLM to filter and summarise stories based on your interests, produces a daily digest, and optionally generates a TTS podcast episode.

## Setup

### 1. Environment variables

Copy `.env.example` to `.env` and fill in the values:

```bash
cp .env.example .env
```

Key variables:

| Variable | Description |
|---|---|
| `SECRET_KEY` | Random secret for session signing. Generate with `openssl rand -hex 32`. |
| `IMAP_PASSWORD` | Password for your mail account. Use an app password. |
| `GMAIL_CLIENT_ID` | Deprecated: only for the [Gmail API connection](#gmail-api-deprecated). |
| `GMAIL_CLIENT_SECRET` | Deprecated: only for the Gmail API connection. |
| `ANTHROPIC_API_KEY` | Anthropic API key — used when the LLM provider is set to Anthropic (optional). |
| `OPENAI_API_KEY` | OpenAI API key — used for OpenAI-compatible LLM or TTS providers (optional). |
| `OPENAI_TTS_API_KEY` | Separate API key for TTS when using a different service for digest and TTS (optional, falls back to `OPENAI_API_KEY`). |
| `ELEVENLABS_API_KEY` | ElevenLabs API key — used when the TTS provider is set to ElevenLabs (optional). |
| `MLFLOW_TRACKING_URI` | MLflow tracking server URL — enables LLM call tracing when set (optional). |
| `MLFLOW_EXPERIMENT_NAME` | MLflow experiment to log traces under (optional, defaults to `"Default"`). |

### 2. Mail folder

Earlybird reads a single folder, not your whole inbox. Create a folder (e.g. `Newsletters`) in your mail account and add a filter that moves incoming newsletters into it.

The folder is opened read-only: Earlybird never moves, flags or deletes your mail. It records which emails it has already covered in its own database.

### 3. Install and run

```bash
make install   # install Python deps + frontend deps + pre-commit hook
make db-init   # apply all migrations (creates DB on first run)
make dev       # run with hot reload
```

To generate audio for long episodes outside Docker you also need [ffmpeg](https://ffmpeg.org/) on your `PATH`. The Docker image includes it.

### 4. Connect your mail

Put `IMAP_PASSWORD` in `.env`, then in **Settings → Email** choose **IMAP** and fill in the server, username and folder. Use **Check inbox** on the dashboard to test the connection.

| Provider | Server | Port | Security |
|---|---|---|---|
| Thundermail | `mail.thundermail.com` | 993 | SSL/TLS |
| Gmail | `imap.gmail.com` | 993 | SSL/TLS |

Both need an app password rather than your normal password ([Thundermail instructions](https://support.tb.pro/hc/en-us/articles/46805020320275-Create-an-App-Password)). The username is your full email address.

### Gmail API (deprecated)

> **Deprecated.** The Gmail API connection still works but will be removed in a future release. Use IMAP instead. Existing installs stay on Gmail until you change **Settings → Email → Connection**. The first IMAP run re-reads everything in the folder within the lookback window, including emails already covered through Gmail.

It uses OAuth and Gmail labels: emails with your chosen label are read, then tagged with a "processed" label.

You need a Google Cloud project with the Gmail API enabled and an OAuth2 client to let Earlybird read your inbox.

**Create the project and enable Gmail:**

1. Go to [Google Cloud Console](https://console.cloud.google.com/) and create a new project (e.g. `earlybird`).
2. In the left menu go to **APIs & Services → Library**, search for **Gmail API**, and click **Enable**.

**Configure the OAuth consent screen:**

1. Go to **APIs & Services → OAuth consent screen**.
2. Choose **External** (even for personal use — Internal requires a Workspace account).
3. Fill in the required fields:
   - App name: `Earlybird`
   - User support email: your Gmail address
   - Developer contact email: your Gmail address
4. Click through **Scopes** (no extra scopes needed here — they're requested at runtime) and **Test users**.
5. On the **Test users** step, add your own Gmail address. While the app is in "Testing" mode only listed test users can authorise it.
6. Save and continue through to the summary.

**Create OAuth2 credentials:**

1. Go to **APIs & Services → Credentials** and click **+ Create Credentials → OAuth client ID**.
2. Choose **Web application** as the application type.
3. Give it a name (e.g. `Earlybird web`).
4. Under **Authorised redirect URIs** add the callback URL for your deployment:
   - Local dev: `http://localhost:8000/auth/gmail/callback`
   - Production (behind Traefik): `https://earlybird.yourdomain.com/auth/gmail/callback`
5. Click **Create**. Copy the **Client ID** and **Client secret** — you'll need them next.

**Authorise:** set `GMAIL_CLIENT_ID` and `GMAIL_CLIENT_SECRET`, choose **Gmail API** in Settings, then visit `http://localhost:8000/auth/gmail`. The token is saved to `data/token.json` and refreshed automatically.

## Docker

### Prerequisites

- [Docker](https://docs.docker.com/get-docker/) and Docker Compose v2 (`docker compose`)
- A filled-in `.env` file (see [Environment variables](#1-environment-variables) above)

### Running standalone (port 8000)

```bash
cp .env.example .env      # fill in SECRET_KEY, IMAP_PASSWORD, and at least one LLM API key
mkdir -p data             # persisted DB and audio live here
make docker-up            # builds image and starts container
```

The app is now available at `http://localhost:8000`.

### First-run setup

1. **Create your account.** On first startup the container generates a one-time pairing code. Check the logs:

   ```bash
   docker compose logs earlybird | grep "Pairing code"
   ```

   Visit `http://localhost:8000/auth/signup`, enter the code, and set your password.

2. **Configure settings.** Visit `http://localhost:8000/settings` to set up your [mail connection](#4-connect-your-mail), interest profile, and any optional TTS settings.

### Rebuilding after code changes

```bash
make docker-up   # always rebuilds before starting
```

## Development

```bash
make test    # run pytest
make lint    # auto-fix with ruff
```

Tests use an in-memory SQLite database and mock the mail servers — no live credentials needed.

## MLflow tracing

Earlybird can automatically send LLM call traces to an [MLflow](https://mlflow.org/) tracking server. All LLM and TTS API calls are captured — prompts, responses, latency, and model metadata — with no code changes required.

To enable, set `MLFLOW_TRACKING_URI` in your `.env`:

```bash
MLFLOW_TRACKING_URI=http://localhost:5000
MLFLOW_EXPERIMENT_NAME=earlybird   # optional, defaults to "Default"
```

Tracing is disabled when `MLFLOW_TRACKING_URI` is empty (the default). You can run a local MLflow server with:

```bash
uv run mlflow server --host 0.0.0.0 --port 5000
```

## Database migrations

Schema changes are managed with [Alembic](https://alembic.sqlalchemy.org/). Migrations live in `migrations/versions/`.

On startup (and via `make db-init`) the app automatically runs `alembic upgrade head`, so deployments pick up new migrations without manual intervention.

### Creating a migration

After editing `app/models.py`, autogenerate a migration from the diff:

```bash
make db-migrate msg="add foo column to runs"
```

Review the generated file in `migrations/versions/` before committing — autogenerate is good but not perfect (it won't detect column renames, for example).

### Applying migrations manually

```bash
make db-upgrade    # apply all pending migrations
make db-downgrade  # roll back the last migration
```

Or use Alembic directly for more control:

```bash
uv run alembic current          # show current revision
uv run alembic history          # list all revisions
uv run alembic upgrade head     # apply all pending
uv run alembic downgrade -1     # roll back one step
uv run alembic downgrade base   # roll back everything
```

### Existing databases (pre-migration)

If you have a database created before migrations were introduced, `init_db()` detects the missing `alembic_version` table and stamps it at `head` automatically. No data is lost and no tables are recreated.
