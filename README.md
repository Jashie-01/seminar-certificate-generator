# SertiPy
Batch seminar certificates with verification.

## Run
    python -m venv .venv
    .venv\Scripts\activate        (macOS/Linux: source .venv/bin/activate)
    pip install -r requirements.txt
    python -m unittest discover -s tests -v
    flask --app app run --debug

Test logins: admin1@example.com or participant1@example.com, password Test1234!
Render: build `pip install -r requirements.txt`, start `gunicorn app:app`, and configure `SECRET_KEY`, `BREVO_API_KEY`, `SENDER_EMAIL`, and `PUBLIC_BASE_URL`.

## Participant management
Admins can upload a CSV for batch certificate creation or add one participant to a selected seminar from the Participants page. Individual additions use the same CSV pipeline stages and create a certificate. Batch certificate emails link to the password setup page, where participants can request a separate, one-time link to set or reset their password; it expires after 24 hours. Individual additions email the one-time setup link directly. Sandbox mode simulates email delivery.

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
