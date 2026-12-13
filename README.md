# Expense Tracker — Svelte + FastAPI

This is a new application alongside the Django project. The API maps to the
existing Django PostgreSQL tables (`expenses_user`, `expenses_family`,
`expenses_familymembership`, `expenses_familyjoinrequest`, `expenses_expense`,
and its lookup tables); it does not migrate or replace user, family, or expense
data. The current Django `OrderCategory` lookup and `Expense.order_category_id`
relationship are exposed as Merchant.

## Database safety and cutover status

The supplied `.env.example` contains placeholder Aiven host/password values.
No live database schema, PostgreSQL version, password-hash inventory, backup,
or restore was available to verify. Consequently:

- The mappings below are based on the checked-in Django migration and must be
  compared with the deployed schema before cutover.
- Do not run any migration or seed command against production until a
  restorable backup is verified and the schema map has been reviewed.
- Production startup never creates or alters tables. The only required
  additive migration creates the FastAPI server-side session table.
- The new app supports Django `pbkdf2_sha256` hashes and Argon2 hashes. Unknown
  legacy formats fail closed; inventory every active account's hash algorithm
  on a protected database copy before cutover.
- The local baseline SQL is only for a new, empty local PostgreSQL database;
  it is not a production migration and has no user data.

No automatic cutover is performed. Keep the existing Django service available
for rollback until reads, writes, account logins, and family/expense counts
have been compared on a restored staging copy.

## Requirements and local setup

- Python 3.12+
- Node.js 22+
- PostgreSQL 14+ (PostgreSQL only; no SQLite mode)

Set up the backend against a dedicated development/staging PostgreSQL
database, never a production URL:

```sh
cp .env.example .env
# Replace DATABASE_URL with a PostgreSQL test/development URL and set a random
# APP_SECRET_KEY of at least 32 characters. Do not commit .env.
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In a new empty local database only, apply the schema used for local
development, add the session table, seed options, and create a local account:

```sh
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f migrations/000_local_schema.sql
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f migrations/001_app_sessions.sql
python -m app.cli seed-options
python -m app.cli set-password --username LOCAL_USER_ID
```

For a restored copy of the existing Django database, do not apply
`000_local_schema.sql`; first verify the live schema mapping and take a
restorable backup, then apply only the reviewed additive session migration:

```sh
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f migrations/001_app_sessions.sql
python -m app.cli seed-options
```

Start the Svelte dev server in a second terminal:

```sh
cd frontend
npm ci
npm run dev
```

Vite proxies `/api` to `127.0.0.1:8000`. The static production build is
`frontend/dist`; Nginx serves it and sends only `/api/` to FastAPI.

## API and tests

The interactive API docs are available at `/api/docs` in development only.
`/api/health` is a liveness response and `/api/ready` checks PostgreSQL without
returning connection details. Run the focused hash compatibility tests with:

```sh
cd backend
pip install -r requirements-dev.txt
pytest
```

The current tests do not certify live-schema compatibility or all end-to-end
acceptance paths. Add/run integration tests against an isolated PostgreSQL
test database restored from the same schema before any production cutover.

## Optional local Docker Compose

Compose starts an isolated PostgreSQL container with a named persistent volume,
the API, and an Nginx frontend. It does not use or replace production
PostgreSQL. For the empty Compose database, initialize the sample schema and
options explicitly:

```sh
docker compose up --build -d
docker compose exec -T db psql -U tracker -d expense_tracker -v ON_ERROR_STOP=1 < backend/migrations/000_local_schema.sql
docker compose exec -T db psql -U tracker -d expense_tracker -v ON_ERROR_STOP=1 < backend/migrations/001_app_sessions.sql
docker compose exec api python -m app.cli seed-options
docker compose exec api python -m app.cli set-password --username LOCAL_USER_ID
```

Open [http://localhost:8080](http://localhost:8080). The fixed Compose
credentials are for local disposable development only; never use them outside
that environment. Do not run local baseline SQL or destructive test setup
against production.

## Existing accounts and administrator-assisted password setup

Sign in using the existing User ID and password. Contact email is not a login
alias. Passwords are verified against Django's default PBKDF2-SHA256 encoding;
after a successful verification the app leaves that legacy hash unchanged.
New passwords are stored with Argon2. If the deployed account uses another
hash algorithm, it cannot authenticate until its hash format has been
confirmed or a trusted operator sets a local password.

On a protected host connected to the correct database, a trusted operator can
set an existing user's password without sending it to the shell history:

```sh
sudo systemd-run --wait --pty --collect \
  --property=User=expense-tracker \
  --property=WorkingDirectory=/opt/expense-tracker-svelte-fastapi/backend \
  --property=EnvironmentFile=/etc/expense-tracker/expense-tracker.env \
  /opt/expense-tracker-svelte-fastapi/venv/bin/python -m app.cli set-password --username EXISTING_USER_ID
```

The command prompts twice and never prints the password. Restrict command
access to trusted administrators and verify the target database before use.

On a new local database that has no existing administrator, create a normal
account first, then run this local-only one-time bootstrap command. It asks for
the exact User ID as confirmation and refuses if any active administrator
already exists:

```sh
python -m app.cli bootstrap-admin --username LOCAL_USER_ID
```

Never use public registration or a public API payload to grant administrator
flags. Existing production administrators retain their current flags and
should not need this bootstrap.

## VPS deployment (systemd + Nginx, no Docker)

This deploys the Svelte frontend as static files served by Nginx and runs the
FastAPI backend as a systemd service on `127.0.0.1:8000`. PostgreSQL remains an
external service; this procedure does not install or migrate a local database.
Use a Debian/Ubuntu VPS with a domain pointed at it. Substitute the example
domain, paths, and database connection details below with your own values.

**Production safety gate:** Before connecting to an existing Django database,
review the schema mapping, test password-hash compatibility against a
protected restored copy, verify a restorable backup, and record baseline
account/admin/family/expense counts. Do not cut over until staging checks pass
and a rollback to Django is available.

### 1. Prepare the VPS and application files

Install the system packages. Python must be 3.12 or newer; install Node.js 22
only if you plan to build the frontend on the VPS (Node is not needed at
runtime). If the system `python3` is older than 3.12, install a supported
Python version and use that interpreter for the virtual environment.

```sh
sudo apt update
sudo apt install nginx postgresql-client python3 python3-venv python3-pip
python3 --version
```

Place a reviewed release of the source at
`/opt/expense-tracker-svelte-fastapi/`, including the `backend/`, `frontend/`,
and `deploy/` directories. Do not copy a developer `.env`, `.venv`,
`node_modules`, or local database data to the VPS.

Create the unprivileged service account and writable state directory:

```sh
sudo useradd --system --user-group \
  --home-dir /var/lib/expense-tracker --create-home \
  --shell /usr/sbin/nologin expense-tracker
sudo install -d -o root -g expense-tracker -m 0750 \
  /opt/expense-tracker-svelte-fastapi
sudo install -d -o expense-tracker -g expense-tracker -m 0750 \
  /var/lib/expense-tracker
```

If the service account or directories already exist, verify their owner and
permissions instead of recreating them.

### 2. Build the frontend and install backend dependencies

Build the static frontend with Node.js 22 on a trusted build machine or on the
VPS. If building on the VPS:

```sh
cd /opt/expense-tracker-svelte-fastapi/frontend
npm ci
npm run build
sudo install -d -o root -g root -m 0755 \
  /var/www/expense-tracker-svelte-fastapi
sudo cp -a dist/. /var/www/expense-tracker-svelte-fastapi/
```

For a workstation build, run `npm ci` and `npm run build` in the checked-out
`frontend/` directory, then securely copy `frontend/dist/` to the VPS release
before running the `install` and `cp` commands above.

Install Python dependencies in the path expected by the supplied systemd unit:

```sh
cd /opt/expense-tracker-svelte-fastapi/backend
sudo python3 -m venv /opt/expense-tracker-svelte-fastapi/venv
sudo /opt/expense-tracker-svelte-fastapi/venv/bin/python -m pip install --upgrade pip
sudo /opt/expense-tracker-svelte-fastapi/venv/bin/pip install -r requirements.txt
sudo chown -R root:expense-tracker /opt/expense-tracker-svelte-fastapi
sudo chmod -R g+rX,o-rwx /opt/expense-tracker-svelte-fastapi
```

The service account needs read/execute access to the release files, but should
not be able to modify application code.

### 3. Configure production environment

Create a root-owned environment file. Do not copy the development `.env` or
put this file in source control:

```sh
sudo install -d -o root -g root -m 0700 /etc/expense-tracker
sudo install -o root -g root -m 0600 /dev/null \
  /etc/expense-tracker/expense-tracker.env
sudoedit /etc/expense-tracker/expense-tracker.env
```

Enter values like these, replacing every placeholder. Generate the secret with
`openssl rand -hex 32` and paste its output as `APP_SECRET_KEY`. URL-encode
special characters in the database username/password. Use the existing
PostgreSQL database, and ensure its network allowlist permits connections from
the VPS.

```dotenv
DATABASE_URL=postgresql://DB_USER:URL_ENCODED_PASSWORD@DB_HOST:DB_PORT/DB_NAME?sslmode=require
APP_SECRET_KEY=PASTE_A_RANDOM_SECRET_OF_AT_LEAST_32_CHARACTERS
APP_ENV=production
ALLOWED_HOSTS=expenses.example.com
TRUSTED_ORIGINS=https://expenses.example.com
TIME_ZONE=Asia/Kolkata
CURRENCY=INR
CURRENCY_SYMBOL=₹
DB_POOL_SIZE=2
DB_MAX_OVERFLOW=1
DB_POOL_TIMEOUT_SECONDS=10
DB_POOL_RECYCLE_SECONDS=1800
SESSION_TTL_HOURS=336
```

`ALLOWED_HOSTS` must match the public hostname. `TRUSTED_ORIGINS` must be the
exact HTTPS origin (no path). Keep the environment file mode `0600`; never print
it in logs or pass the database password directly on a command line.

### 4. Check the database and apply only the reviewed session migration

Use the database administrator/owner credentials for this step. `psql` will
prompt for the password; the password is not included in the command history.
First check whether the additive session table already exists:

```sh
psql "host=DB_HOST port=DB_PORT dbname=DB_NAME user=DB_USER sslmode=require" \
  -v ON_ERROR_STOP=1 \
  -c "SELECT COALESCE(to_regclass('public.app_sessions')::text, 'missing');"
```

Only if it reports `missing`, and after the backup/schema review above, apply:

```sh
psql "host=DB_HOST port=DB_PORT dbname=DB_NAME user=DB_USER sslmode=require" \
  -v ON_ERROR_STOP=1 \
  -f /opt/expense-tracker-svelte-fastapi/backend/migrations/001_app_sessions.sql
```

Never apply `000_local_schema.sql` to the existing Django database. Do not run
`seed-options` on a live database unless the existing lookup data has been
reviewed and seeding is explicitly needed.

### 5. Install and start the FastAPI systemd service

The supplied service file reads the protected environment file and runs one
unprivileged Uvicorn worker bound to loopback:

```sh
sudo install -o root -g root -m 0644 \
  /opt/expense-tracker-svelte-fastapi/deploy/systemd/expense-tracker.service \
  /etc/systemd/system/expense-tracker.service
sudo systemctl daemon-reload
sudo systemctl enable --now expense-tracker
sudo systemctl status --no-pager expense-tracker
```

Check backend liveness and the database connection locally on the VPS:

```sh
curl -fsS http://127.0.0.1:8000/api/health
curl -fsS http://127.0.0.1:8000/api/ready
```

The expected responses are `{"status":"ok"}` and
`{"status":"ready","database":"connected"}`. If startup or readiness fails,
inspect `sudo journalctl -u expense-tracker -n 100 --no-pager`.

### 6. Configure Nginx and HTTPS

Point the domain's DNS record at the VPS and allow inbound ports 80 and 443 in
the VPS/cloud firewall. If using UFW, ensure SSH is allowed before changing
firewall rules.

If a valid certificate is not already present, first create a temporary
HTTP-only Nginx site for the domain and web root
`/var/www/expense-tracker-svelte-fastapi` with:

```nginx
server {
    listen 80;
    server_name expenses.example.com;
    root /var/www/expense-tracker-svelte-fastapi;
    location /.well-known/acme-challenge/ { try_files $uri =404; }
    location / { try_files $uri $uri/ /index.html; }
}
```

Enable that site, run `sudo nginx -t`, reload Nginx, then obtain a Let's Encrypt
certificate (replace the domain and email):

```sh
sudo apt install certbot
sudo certbot certonly --webroot \
  -w /var/www/expense-tracker-svelte-fastapi \
  -d expenses.example.com \
  --email ADMIN_EMAIL --agree-tos --no-eff-email
```

Install the supplied final Nginx configuration, replacing `expenses.example.com`
and certificate paths if your domain differs:

```sh
sudo cp /opt/expense-tracker-svelte-fastapi/deploy/nginx/expense-tracker.conf \
  /etc/nginx/sites-available/expense-tracker
sudoedit /etc/nginx/sites-available/expense-tracker
# Run this only if the site is not already enabled from the temporary HTTP site.
sudo ln -s /etc/nginx/sites-available/expense-tracker \
  /etc/nginx/sites-enabled/expense-tracker
sudo nginx -t
sudo systemctl reload nginx
```

If the site is already enabled from the temporary HTTP-only step, keep its
symlink and replace the file contents rather than creating a second link.
Disable or adjust any conflicting default site only after checking that no
other hosted sites depend on it.

Verify the public endpoints:

```sh
curl -fsS https://expenses.example.com/api/health
curl -fsS https://expenses.example.com/api/ready
```

Then test sign-in, admin permissions, family boundaries, CRUD ownership, and
report totals on staging before cutover. Keep Django available for rollback and
compare post-cutover counts.

### Updates and operations

For a release, build and copy the new frontend `dist/` files, update the backend
release and dependencies as needed, then restart and verify:

```sh
sudo systemctl restart expense-tracker
sudo nginx -t && sudo systemctl reload nginx
sudo systemctl status --no-pager expense-tracker
sudo journalctl -u expense-tracker -n 100 --no-pager
```

Pool defaults are two connections plus one overflow for one worker. Confirm the
actual PostgreSQL/Aiven connection limit and reserve capacity for other
clients, migrations, monitoring, and administration before changing them.
Expired server-side sessions are removed with
`python -m app.cli cleanup-sessions`; run it in a one-shot systemd unit using
the same `User`, `WorkingDirectory`, and `EnvironmentFile` settings as the
service, then schedule that unit daily if the app remains in service. No
cleanup process or extra worker runs automatically.

## Important limitations before production use

- Production schema and backup/restore were not independently inspected.
- Full PostgreSQL integration, restored-database migration rehearsal, TLS,
  Nginx, systemd, and VPS resource/connection checks remain deployment gates.
- This initial build includes the core tracker, family workflows, user and
  family reporting, lookup administration, session-based authentication, and
  deployment examples. It does not automatically remove any legacy lookup or
  relationship, including the existing merchant relationship.
