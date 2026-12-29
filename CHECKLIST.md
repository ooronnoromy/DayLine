# Development checklist

## Phases

- [x] 1. Architecture, database, accounts, design system, navigation, dashboard
- [x] 2. Day planner, tasks, calendar, weekly planner
- [x] 3. University, attendance, CGPA, exams, assignments
- [x] 4. Coding tracker, projects, roadmaps, snippets, focus timer, flashcards
- [x] 5. Habits, goals, notes, journal, finance, wellness
- [x] 6. Analytics, reports, notifications, assistant, installable app
- [x] 7. Security review, phone layout, production settings, fresh installation

## Checked

- 90 backend tests, on PostgreSQL 16 and on SQLite
- 14 browser steps in Chromium against a production-style server, on desktop and phone sizes
- Fresh installation from an empty folder on Linux
- The Docker image, built and started with PostgreSQL and Railway's variables (not on Railway itself)
- Celery with Redis, reminders without Redis, database backup and restore

## Simpler than the plan

- **Live updates:** Django Channels is not used. The timer checks the server when you come back to the page, and other pages show changes after a reload.
- **Small interactions** use plain JavaScript and HTMX. Alpine.js is not used, because it would weaken the script protection.
- **Notes** use Markdown with a toolbar and a live preview, not a "what you see is what you get" editor.
- **Bangla** covers the menu only.
- **PDF** files are made with the browser's Print > Save as PDF.
- **Import** reads Dayline backups and Codeforces submissions. Other coding sites are entered by hand.
- **Calendar sync** is one-way: Google Calendar and others can subscribe to Dayline.
- **Eisenhower matrix** sorts tasks by itself. Cards are not dragged between boxes.
- **Wallpapers** are built-in patterns. You cannot upload your own picture.
- **Offline:** some pages can be read and new tasks can be added. Other changes need internet.

## Not tested

- A real phone, Railway itself, and Windows
- Real email, Google sign-in, Turnstile, an AI provider, Codeforces, and push messages from real push services. These were tested with stand-ins or not at all, because they need keys or internet access.
