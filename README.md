# Dayline

Plan your day, your studies, your code and your money in one place. Built with Django and PostgreSQL for a CSE student at a university in Bangladesh.

## Start on Windows (PowerShell, VS Code)

You need [Python 3.12 or newer](https://www.python.org/downloads/). Open the `dayline` folder in VS Code (File > Open Folder), then open a terminal (Terminal > New Terminal). Run these one at a time.

```powershell
python -m venv .venv
```
```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```
```powershell
Copy-Item .env.example .env
```
```powershell
.\.venv\Scripts\python.exe manage.py migrate
```
```powershell
.\.venv\Scripts\python.exe manage.py runserver
```

Open http://127.0.0.1:8000 and create your account. Press Ctrl+C in the terminal to stop.

This uses a small SQLite file, `db.sqlite3`, so you can start at once. Move to PostgreSQL (below) before you rely on the app.

On Mac or Linux, use `.venv/bin/python` and `cp .env.example .env`.

**Admin pages** at `/admin/` need a superuser:

```powershell
.\.venv\Scripts\python.exe manage.py createsuperuser
```

**Reminders** are sent by a second program. Keep it open in another terminal:

```powershell
.\.venv\Scripts\python.exe manage.py run_reminders --forever
```

**Example records.** Create a separate account in the app first, then fill it. `--remove` erases everything in that account, so never use your real one.

```powershell
.\.venv\Scripts\python.exe manage.py sample_data --email demo@example.com
```

## PostgreSQL

1. Install [PostgreSQL](https://www.postgresql.org/download/windows/) and remember the password you choose for `postgres`.
2. Open **SQL Shell (psql)** from the Start menu, sign in, and run these with your own password:

```sql
CREATE USER dayline WITH PASSWORD 'choose-a-password' CREATEDB;
CREATE DATABASE dayline OWNER dayline;
```

3. In `.env`, remove the `#` before `DATABASE_URL` and put your password in. Then run `migrate` again.

Records do not move by themselves. To take them along, download a backup in Settings before you switch, then restore it in your new account.

## Docker

Put a `SECRET_KEY` and a `DB_PASSWORD` in `.env`, then run:

```powershell
docker compose up --build
```

It starts PostgreSQL, Redis, the website, a Celery worker and the scheduler, at http://localhost:8000.

## Put it online with Railway

1. Put this folder in a GitHub repository, or install the Railway command-line tool and use `railway up` in this folder.
2. Make a Railway project. Add the app, and add a **PostgreSQL** database.
3. If this folder is not the top of the repository, set the app's **Root Directory** to the folder that holds `Dockerfile`. In the app's settings, set the **Healthcheck Path** to `/healthz` and its timeout to `180`.
4. Add a **volume** to the app at `/data`. Uploaded files are kept there.
5. Under **Variables**, add:

| Name | Value |
| --- | --- |
| `DATABASE_URL` | `${{Postgres.DATABASE_URL}}` (`Postgres` is the name of the database service). The app does not start without it |
| `SECRET_KEY` | a new random text, see `.env.example` |
| `MEDIA_ROOT` | `/data/media` |
| `RAILWAY_RUN_UID` | `0` (lets the app write to the volume) |
| `VAPID_PRIVATE_KEY` | for notifications, see below |
| `VAPID_CONTACT` | `mailto:` and your email |

6. Under **Networking**, generate a domain, then deploy again so the app learns its address. For your own domain, also set `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` and `SITE_URL`, see `.env.example`.
7. Create your account, then set `ALLOW_REGISTRATION` to `0`. Nobody else can register after that.

The database is prepared and reminders start by themselves. Run only one copy of the app if you do not use Redis.

## On your phone

Open your `https://` address in Chrome (Android) and choose **Install app**. On an iPhone, open it in Safari, tap **Share**, then **Add to Home Screen**. Then go to **Notifications** and turn them on for that device.

Phones allow notifications only on `https://` addresses. They also need a key, which you make once and keep:

```powershell
.\.venv\Scripts\python.exe manage.py make_push_key
```

## Android app with full-screen alarms

The `android` folder is an Android app (Android 10 or newer) that shows your Dayline and rings for your reminders like an alarm clock, also on the lock screen and without internet. It looks for reminders added on other devices about every 15 minutes, and at once when you open it.

Put your address in `android/gradle.properties`, then build it with Android Studio, or:

```powershell
cd android
```
```powershell
.\gradlew.bat assembleRelease
```

The app is `android/app/build/outputs/apk/release/app-release.apk`. It is signed with `android/dayline.keystore` and `android/keystore.properties`. Git leaves these two out: **keep a private copy**, because an installed app can only be updated with the same key. Raise `versionCode` in `android/app/build.gradle` for each update, and copy the new file to `downloads/Dayline.apk`: the website offers that one under Settings and Reminders.

## Features that need your own keys

Everything else works without them. The names are explained in `.env.example`.

| Feature | Needs |
| --- | --- |
| Email confirmation, password reset, sign-in codes, email reminders | an email (SMTP) service |
| Phone and browser notifications | `VAPID_PRIVATE_KEY` |
| Continue with Google | a Google OAuth client. Return address: `https://YOUR-DOMAIN/accounts/google/login/callback/` |
| Robot check at sign-up | Cloudflare Turnstile keys |
| AI answers in the assistant | OpenRouter, or another provider with the same API |

Without an email service there is no way to reset a forgotten password except on the server:

```powershell
.\.venv\Scripts\python.exe manage.py changepassword you@example.com
```

The AI provider is used only after you turn it on in Settings. It never receives your journal, your money records, or your notes (a note is sent only if you allow sharing and confirm that note).

## Backup and restore

**Your own records:** Settings > Data has a backup download and a restore. Attached files are not part of it.

**The whole database:**

```powershell
pg_dump -Fc "postgres://dayline:PASSWORD@127.0.0.1:5432/dayline" -f backup.dump
```
```powershell
pg_restore --clean --if-exists --no-owner -d "postgres://dayline:PASSWORD@127.0.0.1:5432/dayline" backup.dump
```

Restoring replaces what is in the database. Copy the `media` folder as well.

## Tests

```powershell
.\.venv\Scripts\python.exe manage.py test
```

The browser test needs [Node.js](https://nodejs.org). Start Dayline with a development database, then in another terminal:

```powershell
cd tests/e2e
```
```powershell
npm install
```
```powershell
npx playwright install chromium
```
```powershell
npm test
```

## How it is built

| Folder | What is inside |
| --- | --- |
| `config` | settings, addresses, Celery |
| `apps/core` | the shared base model, the list of all record types, forms, search, archive, backup, API |
| `apps/accounts` | users, settings, sign-in history |
| `apps/planner` | tasks, events, calendar, the day-planning rules |
| `apps/academics` | semesters, routine, attendance, marks, CGPA |
| `apps/developer`, `study`, `personal`, `finance`, `wellness` | one app for each part |
| `apps/insights` | dashboard, scores, reports |
| `apps/notify`, `apps/assistant` | reminders and the assistant |
| `frontend` | the Tailwind source. The finished file is in `static/css` |

**Privacy between users.** Every record belongs to one user. Views, forms and the API read records only through `Model.objects.mine(user)`, and the tests try to reach another student's records through every address.

**API.** `/api/v1/` has one address for each record type, such as `/api/v1/tasks/`. Make a key in Settings and send it as `Authorization: Token YOUR_KEY`. The journal is left out on purpose.

**Grades.** No grading policy is built in. Enter your university's official scale once, under CGPA calculator.

**Changing the look.** Node.js is needed only for this. In `frontend`, run `npm install`, then `npm run build`.

See `CHECKLIST.md` for what is done, what is simpler than planned, and what has not been tested.
