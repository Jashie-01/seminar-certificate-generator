# SertiPy
Batch seminar certificates with verification.

## Run
    python -m venv .venv
    .venv\Scripts\activate        (macOS/Linux: source .venv/bin/activate)
    pip install -r requirements.txt
    python -m unittest discover -s tests -v
    python -m scripts.seed
    flask --app app run --debug

Local sample logins: `admin1@example.com` and `participant1@example.com`, password `Test1234!`. Render requires separate `SEED_ADMIN_PASSWORD` and `SEED_PARTICIPANT_PASSWORD` values; the deployed app will not start without them and `SECRET_KEY`.

## Render demo deployment
Create a Python web service connected to this repository. Use build command `pip install -r requirements.txt` and start command `gunicorn app:app`. Set `SECRET_KEY`, `SEED_ADMIN_PASSWORD`, `SEED_PARTICIPANT_PASSWORD`, `BREVO_API_KEY`, and `SENDER_EMAIL`; set `PUBLIC_BASE_URL` to the service URL after Render assigns it. Never put these secrets in Git or share them in chat. The app creates sample data on first startup.

The free service stores SQLite on an ephemeral filesystem. Restarts and redeploys can erase user-created data; the app then recreates sample data. Use this free deployment for a demo with sample data only, not for real participant records.

## Participant management
Admins can upload a CSV for batch certificate creation or add one participant to a selected seminar from the Participants page. Individual additions use the same CSV pipeline stages and create a certificate. Batch certificate emails link to the password setup page, where participants can request a separate, one-time link to set or reset their password; it expires after 24 hours. Individual additions email the one-time setup link directly. Sandbox mode simulates email delivery.

Participants can edit their details and change their password from `/profile`.

The participant dashboard provides an account summary and recent certificates. `/certificates` shows all issued certificates with preview and download actions. The public `/verify` page keeps its public layout, while signed-in participants see the verification form in an authenticated card layout.

## Public verification
The landing page links to the standalone `/verify` page. Certificate QR codes open `/verify?code=...` directly, where anyone can check whether a certificate code is valid.

## Pipeline
The pipeline runs Acquire, Validate, Clean, Process, and Store in order. Serve represents the REST API and pages that consume stored data; it is not another pipeline stage. Email delivery runs separately.

```mermaid
flowchart LR
  A[Acquire CSV] --> B[Validate]
  B -->|valid| C[Clean]
  B -->|invalid| X[Error log]
  C --> D[Process certificate data] --> E[(Store in SQLite)] --> F[Serve: REST API and pages]
```

The admin System Pipeline page displays the latest run's stage results and keeps older runs in a scrollable history. Acquire's input count is the number of CSV data rows, excluding the header.

## Suggested ownership (review, test and commit your own part)
- Member A: pipeline/, services/, data/
- Member B: app.py, routes/, db.py, scripts/
- Member C: templates/, static/, docs/, README.md

## Not built yet
Participant event sign-up, architecture and Compare pages, AI slop version, full 17-section README, full test coverage. Seminars are free.

## AI usage
First version of the code generated with Claude (Anthropic).
