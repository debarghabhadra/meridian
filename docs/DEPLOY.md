# Deploying Meridian

Meridian is one Python process (standard-library HTTP server, no framework) plus one SQLite file. It needs
Python 3.9+ and the five packages in `requirements.txt`. Put it behind HTTPS: the server itself speaks plain HTTP.

## 1. Settings

Copy `.env.example` and fill it in (or set the same variables in your hosting platform). The important ones:

| Variable | What it does |
|---|---|
| `MERIDIAN_ENV=production` | Turns on the start-up safety checks, binds to `0.0.0.0`, sends HSTS, and stops the four published demo accounts from being created. |
| `MERIDIAN_SECRET` | Signs sign-in tokens. 32+ random characters: `python -c "import secrets; print(secrets.token_urlsafe(48))"`. The server refuses to start in production without it. |
| `MERIDIAN_ADMIN_EMAIL`, `MERIDIAN_ADMIN_PASSWORD` | The first administrator, created when the database is new (password 10+ characters). |
| `MERIDIAN_DB` | Path of the SQLite database. Put it on a persistent disk or volume, or every restart starts empty. |
| `PORT` | Port to listen on (most platforms set it for you; default 8000). |
| `MERIDIAN_PUBLIC_DEMO=1` | Optional: adds a "Try the demo" button to the sign-in page. It signs visitors in as a shared read-only account (no password, cannot change settings, no Admin page). The server refuses it while real data is loaded. Use only with synthetic data. |
| `MERIDIAN_DEMO_USERS=1` | Optional: also create the four demo accounts (for a public demo only; the app shows a warning until their passwords are changed). |

In production the server refuses to start if the secret is missing or short, if password hashing was weakened,
or if there is no account to sign in with. Sign-in tokens last 8 hours.

## 2. Accounts

There is no sign-up page by design. After the first admin exists, add people from a shell on the server:

```bash
python -m scripts.manage_users add lead@college.edu welfare_lead --name "Welfare Lead"
python -m scripts.manage_users add coord@college.edu academic_coordinator --scope "School of Computer Science & Engineering"
python -m scripts.manage_users list
python -m scripts.manage_users disable someone@college.edu      # also signs them out everywhere
```

Roles: `admin` (datasets, upload, audit log), `welfare_lead` and `researcher` (all analysis pages),
`academic_coordinator` (cohort pages limited to one program).

## 3. Run it

**Docker** (any host or platform that runs containers):

```bash
docker build -t meridian .
docker run -d --name meridian -p 8000:8000 -v meridian-data:/data --env-file .env meridian
```

The image runs as a non-root user, keeps the database in the `/data` volume and has a health check on `/api/health`.

**Without Docker** (a VM):

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
set -a; . ./.env; set +a          # load the settings
python -m backend.server
```

Keep it running with your process manager (systemd, supervisor, or the platform's). Example systemd unit:

```ini
[Service]
WorkingDirectory=/opt/meridian
EnvironmentFile=/opt/meridian/.env
ExecStart=/opt/meridian/.venv/bin/python -m backend.server
Restart=on-failure
User=meridian
```

## 4. HTTPS

Put a reverse proxy in front, for example Caddy (it gets certificates automatically):

```
meridian.example.org {
    reverse_proxy 127.0.0.1:8000
}
```

On a platform such as Render, Railway or Fly.io, HTTPS is provided; point it at the Dockerfile and attach a disk at `/data`.

## 5. First start and data

On first start the warehouse is built from the bundled synthetic file (`data/student_wellbeing_synthetic_signal.csv`),
so the dashboard is never empty; every page carries a "Synthetic" tag. To use real responses, sign in as admin and
upload the Google Forms CSV export (Admin -> Upload), choosing "Real survey data". Datasets sit side by side; switch
the active one from the header. Never commit real exports to the repository (`.gitignore` excludes `data/real/`,
`real_*.csv` and `*.db`).

## 6. Before going live

* Ethics approval and a consent statement on the form; the first question must be the consent question.
* Keep "Collect email addresses" and "Limit to 1 response" off in Google Forms, so answers stay anonymous.
* Back up the database file (it holds the warehouse, accounts and audit log): `sqlite3 /data/meridian.db ".backup backup.db"`.
* Sizing: 1,000 responses run comfortably in 512 MB of memory. The first visit to Clusters builds an n x n distance
  matrix (measured on the 5,367-row file: about 400 MB peak and 20 seconds); later visits are instant until the
  active dataset changes. Allow 1 GB for datasets of around 5,000 responses.

## What was and was not tested

Tested here: the production start-up checks, the admin-from-environment account, the account script, security headers,
and the full test-suite against the same server module. Not tested here: the Docker build itself (Docker was not
available in the build environment), and running on a hosting platform.
