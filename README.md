# SertiPy

SertiPy is a seminar certificate generator and mail-merge application for the CS-20 case study. Organizers manage seminars, import participant CSV files, generate PDF certificates with unique verification codes and QR codes, send them by email, and track delivery. Participants can manage their details and access certificates; anyone can verify a code on the public page.

**Seminar fees:** Seminars are free. The application does not collect payments.

**Live Render URL:** [https://seminar-certificate-generator.onrender.com/](https://seminar-certificate-generator.onrender.com/) (provided by the team; verify the route and availability before submission).

## Problem statement

Organizers often create seminar certificates and send them one at a time. This takes time and makes it harder to validate participant data, track failed delivery, and confirm whether a certificate is genuine. SertiPy automates these steps while keeping public verification available by code or QR.

## Features

- Admin login, profile editing, seminar management, participant management, and edit/delete controls.
- CSV acquisition, validation, cleanup, certificate processing, SQLite storage, and a logged Serve stage.
- PDF certificate generation with unique codes, QR verification, and self-hosted Inter fonts.
- Brevo HTTP email delivery, delivery logs, and retry actions.
- Participant password setup links, profile editing, certificate previews, and PDF downloads.
- Public certificate verification and a JSON seminar API.
- Responsive Architecture and Compare pages.
- Twenty seeded accounts for each role and twenty sample records in each main data table.

## Screenshots

The comparison page is available at `/compare` and includes supplied screenshot pairs for the batch generator, delivery log, landing page, certificate verification, and participant dashboard. The images are stored in `static/comparisons/`.

## Technology stack and installed modules

The backend, data processing, and tests are Python. The UI uses Flask templates, HTML, CSS, and small JavaScript files without a JavaScript framework.

| Package | Installed version |
| --- | --- |
| blinker | 1.9.0 |
| certifi | 2026.11.20 |
| charset-normalizer | 3.5.3 |
| click | 8.5.1 |
| Flask | 3.1.3 |
| fonttools | 4.69.1 |
| fpdf2 | 2.9.0 |
| gunicorn | 27.0.1 |
| idna | 3.21 |
| itsdangerous | 2.2.0 |
| Jinja2 | 3.1.6 |
| MarkupSafe | 3.0.4 |
| Pillow | 13.0.0 |
| pip | 26.2.1 |
| python-dotenv | 1.1.1 |
| requests | 2.34.2 |
| urllib3 | 2.8.0 |
| Werkzeug | 3.1.9 |

These are from the workspace Python environment. Direct dependencies are pinned in [requirements.txt](./requirements.txt). `unittest` and `sqlite3` are part of Python's standard library.

## Local setup

Run commands from the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
python -m scripts.seed
python -m unittest discover -s tests -v
flask --app app run --port 8000 --debug
```

The local seed accounts use `admin1@example.com` and `participant1@example.com`, both with the test-only password `Test1234!`. Do not use these credentials in a public deployment. The app also seeds sample data on normal startup when the database is empty.

## Architecture

The in-app architecture page is available at `/architecture`; the standalone document is [docs/architecture.html](./docs/architecture.html).

```mermaid
flowchart LR
  Browser[Admin and participant browser] --> Flask[Flask routes and JSON API]
  Flask --> Acquire[Acquire] --> Validate[Validate] --> Clean[Clean]
  Clean --> ParticipantModel[Participant model] --> Process[Process]
  Process --> CertificateModel[Certificate model] --> Store[Store] --> Serve[Serve]
  Clean -. invalid row .-> Errors[Pipeline error log]
  Store --> SQLite[(SQLite)]
  Serve --> SQLite
  Flask --> Mailer[Email service] --> Brevo[Brevo HTTP API]
  Mailer --> PDF[Certificate PDF service] --> QR[goQR HTTP API]
```

The app separates `routes/`, `pipeline/`, `models/`, `services/`, `templates/`, `static/`, `tests/`, `scripts/`, `data/`, and `docs/`. The public Architecture page describes these responsibilities and the Render storage boundary.

## Pipeline

`python -m pipeline.run` runs six classes in order: Acquire, Validate, Clean, Process, Store, and Serve. Each stage logs input count, output count, errors, status, and elapsed time. The pipeline uses `Participant` and `Certificate` models; email delivery is performed after storage and is not a pipeline stage.

The admin System Pipeline page displays the latest run and prior stage logs. Full details and the Mermaid diagram are in [docs/pipeline.md](./docs/pipeline.md).

## REST API

API failures use JSON shaped as `{"error": "..."}`. Writes require an admin session: anonymous requests receive 401 and logged-in non-admin users receive 403.

| Method | Endpoint | Access | Success | Common errors |
| --- | --- | --- | --- | --- |
| GET | `/api/seminars` | Public | 200, JSON list | 405, JSON error |
| GET | `/api/seminars/<id>` | Public | 200, JSON seminar | 404, 405, JSON error |
| POST | `/api/seminars` | Admin | 201, JSON ID | 400 validation, 401 unauthenticated, 403 forbidden |
| PUT | `/api/seminars/<id>` | Admin | 200, JSON ID | 400 validation, 401 unauthenticated, 403 forbidden, 404 missing seminar |
| DELETE | `/api/seminars/<id>` | Admin | 204, empty body | 401 unauthenticated, 403 forbidden, 404 missing seminar |

Seminar fields are validated on the server. No duplicate-seminar 409 rule is defined because the project has not specified which fields make two seminars duplicates.

## External APIs

- **Brevo:** `services/mailer.py` sends email through `https://api.brevo.com/v3/smtp/email` over HTTPS. SMTP is not used.
- **goQR:** `services/certificate.py` requests QR images from `https://api.qrserver.com/v1/create-qr-code/`.
- Tests mock HTTP requests with `unittest.mock.patch`; the test suite must not access the internet.

## Environment variables

Copy `.env.example` to `.env` for local configuration. Never commit `.env` or real credentials.

| Variable | Purpose |
| --- | --- |
| `SECRET_KEY` | Flask session signing; required on Render. |
| `SEED_ADMIN_PASSWORD` | Password for deployed sample admin accounts; required on Render. |
| `SEED_PARTICIPANT_PASSWORD` | Password for deployed sample participant accounts; required on Render. |
| `BREVO_API_KEY` | Brevo API credential for email delivery. |
| `SENDER_EMAIL` | Verified sender address for Brevo. |
| `PUBLIC_BASE_URL` | Public site URL used in password setup and certificate links. |
| `CONTACT_EMAIL` | Public support email; not a secret. |
| `SIGNATORY` | Optional fallback signatory name for certificates without saved signatories. |

Render also provides `RENDER` and `RENDER_EXTERNAL_URL`; the latter can supply the public base URL.

## Sample data

Run `python -m scripts.seed`. The seed script creates:

| Table/data | Seed count |
| --- | ---: |
| Admin users | 20 |
| Participant users | 20 |
| Seminars | 20 |
| Certificates | 20 |
| Delivery records | 20 |
| Pipeline-run records | 20 |
| Raw CSV participant rows | 23 |

The raw CSV is [data/raw/participants.csv](./data/raw/participants.csv). Seed passwords are only for local/demo use; Render requires separate environment values.

## Testing

Run the required suite with:

```powershell
python -m unittest discover -s tests -v
```

Tests use `unittest` and Flask's test client. Each pipeline stage has positive, negative, and boundary cases. Custom pipeline exceptions are asserted, and external HTTP calls are mocked. Test execution results must be recorded in [docs/test-results.txt](./docs/test-results.txt); do not report a passing result unless the command has completed successfully.

## AI draft comparison

The earlier draft is kept on the `ai-slop` branch and must not be deployed. The `/compare` page describes concrete differences between that draft and the engineered version. The AI draft contains 11 test methods by source inspection; run the test command on both versions and add actual results before submission.

## Deployment

The [render.yaml](./render.yaml) Blueprint uses build command `pip install -r requirements.txt` and start command `gunicorn app:app`. Create the web service from the Blueprint and supply the secret environment variables above in Render. Confirm that the URL above is the canonical public URL and set `PUBLIC_BASE_URL` to the appropriate public base URL.

The free Render filesystem is ephemeral. Restarts and redeploys can remove SQLite data, so use the free deployment only for a sample-data demonstration, not for real participant records.

## Course-topic map

| Course topic | File and function/class |
| --- | --- |
| Variables, data types, and arithmetic | `routes/common.py` — `parse_seminar`; `pipeline/run.py` — `_records_in`, `run_pipeline` |
| Strings and string methods | `models/participant.py` — `Participant.__init__`; `pipeline/stages.py` — `Validate.check` |
| `if` / `elif` / `else` | `routes/admin.py` — `change_participant` chooses delete, validation, or update behavior |
| `for`, `while`, `break`, and `continue` | `pipeline/stages.py` — `Clean.run`; `models/certificate.py` — `Certificate.issue` |
| Lists, tuples, and dictionaries | `pipeline/run.py` — `run_pipeline`; `models/participant.py` — `Participant.to_user_values`; `models/certificate.py` — `Certificate.to_record` |
| Functions and modules | `app.py` — `create_app`; behavior is split into the `routes/`, `pipeline/`, `models/`, and `services/` packages |
| Sets | `pipeline/stages.py` — `Clean.run`, `Process.run` |
| Custom exceptions and `try` / `except` / `else` / `finally` | `pipeline/stages.py` — `PipelineError`, `InvalidRowError`; `pipeline/run.py` — `run_pipeline` |
| File input/output | `pipeline/run.py` — CLI block reads `data/raw/participants.csv` |
| Justified recursion | `services/certificate.py` — `fit_size` shrinks certificate text until it fits or reaches a minimum font size |
| Constructors, instance variables, methods, `_protected`, and `__private` members | `models/participant.py` — `Participant`; `models/certificate.py` — `Certificate` |
| Inheritance and polymorphism | `pipeline/stages.py` — `PipelineStage` and subclasses that override `run` |

## AI tools and contributors

- **AI tools:** Claude was used for the initial code draft/review; GitHub Copilot was used for implementation assistance.
- **Contributors:** Three-member BSIT group at Pangasinan State University. The contribution areas below are a suggested split, not a verified activity record; confirm them with all members before submission.

| Member | Suggested contribution area |
| --- | --- |
| Ian Gabriel S. Derilo | Pipeline stages, certificate generation, and related tests |
| Jasmine L. Santos | Flask routes, API behavior, and data management |
| Yasmien G. De Guzman | Templates, responsive styling, and project documentation |

All members should review the integrated project and confirm that the final contribution descriptions match the work they actually completed.
