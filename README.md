# SertiPy

Seminar certificate generation, organization workflows, public verification, and delivery tracking for the CS-20 case study.

**Live URL:** [https://seminar-certificate-generator.onrender.com/](https://seminar-certificate-generator.onrender.com/)

## Problem statement, objectives, and intended users

Organizers often create seminar certificates one at a time. This takes time and makes it harder to validate participant data, track delivery, and confirm whether a certificate is genuine. SertiPy automates these steps while keeping public verification available by code or QR.

Objectives:
- Automate participant validation, certificate creation, public verification, and delivery logging.
- Give administrators tools to manage organizations and pipeline runs.
- Let participants set passwords, manage profiles, and download their certificates.
- Keep seminars free; this system does not collect payments.

Intended users are seminar administrators, verified organization representatives, seminar participants, and the public.

## Features and screenshots

- Admin login, profile, organization management, and pipeline monitoring. Verified organizations manage events, use the Batch Generator, and review their own delivery logs.
- Public organization applications with manual admin approval, public verified profiles, and a verified-organization label on certificate verification pages.
- Public Seminars directory lists all seminars from verified organizations and shows whether applications are open.
- Verified organization accounts can create seminars, review applications, record attendance, and issue certificates directly using the Batch Generator for completed seminars.
- Organizations can also upload a participant CSV for one of their completed seminars, customize certificate wording and signatories, then generate and email certificates directly. The generator is unavailable to administrators and cannot access another organization's seminars.
- Organization accounts have a Participants page with applicant names, email addresses, application statuses, certificates, unique-participant totals, and totals by seminar.
- Each applicant has a detail page showing their application information and certificates successfully delivered from that organization.
- Their Delivery Logs page shows only deliveries from seminars they own and lets them retry failed emails.
- Participants without accounts can create one while applying to an active seminar; applications remain pending until the hosting organization reviews them.
- CSV acquisition, validation, cleanup, certificate processing, SQLite storage, and a logged Serve stage.
- PDF certificates with unique codes, QR verification, and self-hosted Inter fonts.
- Certificates use organizer-provided signatories; participant accounts do not collect signatures.
- Brevo HTTP email delivery, organization-scoped delivery logs, and retry actions. Organization-generated certificates become visible to participants only after successful email delivery; email is simulated when sandbox mode is enabled.
- Participant password setup, profiles, certificate previews, and PDF downloads.
- Public certificate verification and a JSON API used by the verification page.
- Responsive Architecture and Compare pages.
- Twenty seeded admin accounts, twenty participant accounts, and twenty-one organizer accounts, including Microsoft Azure (Demo). Azure owns the seeded historical seminars, participant applications, certificates, and delivery logs so its organizer pages have realistic sample data. Local debug builds include sample-login shortcuts; on Render, seeded organizer accounts use `SEED_PARTICIPANT_PASSWORD`.

Seeded participant names are synthetic, use reserved `example.com` emails, and are not real registrants. Two additional seminar rows are clearly labeled inactive reference samples; they have no host organization, applicants, or certificates. Their public listings were checked on December 15, 2026:

| Reference event | Date and location | Source |
| --- | --- | --- |
| Future of Supply Chain Management: AI, Profitability and Competitive Edge | January 23, 2027 · One Shangri-La Place, Mandaluyong | [Event listing](https://www.eventbrite.com/e/future-of-supply-chain-management-ai-profitability-and-competitive-edge-tickets-2006831977467) |
| Beyond the Job Title: Building a Career Without Limits | February 20, 2027 · South Tower, One Ayala, Makati City | [Event listing](https://www.eventbrite.com/e/beyond-the-job-title-building-a-career-without-limits-tickets-2004953123765) |

The source-backed reference rows are also recorded in [data/philippines_seminar_references.csv](./data/philippines_seminar_references.csv). They are not represented as SertiPy-hosted events and are not open for applications.

The [Compare page](https://seminar-certificate-generator.onrender.com/compare) has five before-and-after screenshot pairs.

| AI draft | Engineered version |
| --- | --- |
| ![AI draft landing page](./static/comparisons/landing-page-ai-draft.png) | ![Engineered landing page](./static/comparisons/landing-page-engineered.png) |
| ![AI draft certificate verification](./static/comparisons/certificate-verification-ai-draft.png) | ![Engineered certificate verification](./static/comparisons/certificate-verification-engineered.png) |

## Tech stack and installed modules

- **Language/runtime:** Python 3.11 or newer.
- **Backend:** Flask.
- **Database:** SQLite.
- **PDF:** fpdf2.
- **Frontend:** HTML templates, CSS, and small vanilla JavaScript files; no JavaScript framework.
- **External HTTP:** requests and python-dotenv.
- **Testing:** Python `unittest` and Flask's test client.
- **Hosting:** Render free web service with Gunicorn.

Installed modules recorded from the workspace Python environment:

| Package | Version |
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

Direct dependencies are pinned in [requirements.txt](./requirements.txt). `unittest` and `sqlite3` are included with Python.

## System architecture

The in-app architecture page is available at `/architecture`; the standalone document is [docs/architecture.html](./docs/architecture.html).

```mermaid
flowchart TD
  Users[Admins, organizations, participants, public] -->|HTTPS pages and JSON| Render[Render: Flask and Gunicorn]
  Render -->|HTML, CSS, JavaScript| UI[Templates and static assets]
  UI -->|HTTP requests| Routes[Flask routes and JSON API]
  Routes -->|Python calls| Services[Pipeline and service modules]
  Services -->|SQL queries| SQLite[(SQLite users, organizations, seminars, seminar applications, certificates, deliveries, pipeline runs; archived certificate requests)]
  Services -->|HTTPS| Brevo[Brevo email API]
  Services -->|HTTPS| GoQR[goQR image API]
  Routes -->|Public code lookup| Verify[Certificate verification]
```

The system is organized into `routes/`, `pipeline/`, `models/`, `services/`, `templates/`, `static/`, `tests/`, `scripts/`, `data/`, and `docs/`. Organizations apply at `/organizations/apply`; an administrator reviews each application and emails the approved contact a secure account setup link. Only administrator-approved organizations appear in the public directory and receive a badge on their public profile and hosted seminar certificate verification pages. A name alone never grants trusted status. Verified organization representatives use `/organization/dashboard` to create and activate seminars, review attendee applications, mark the seminar complete, and record attendance. They use `/organization/generator` to generate and deliver certificates, and `/organization/logs` to review and retry deliveries for seminars they own. People without an account create one from the seminar application form. Admins can add or rename organizations from `/admin/organizations`; renaming updates participant affiliations, while deleting an organization with seminars is blocked to preserve its records. Existing participant organization names are added as unverified records when the admin page is opened. Historical certificate-request rows remain in SQLite, but the request workflow and its pages have been retired. Render's free-tier filesystem is ephemeral, so the deployed SQLite database is for demonstration data, not durable participant records.

Participants can optionally add a Student/Member ID in their profile or while creating an account from a seminar application. Organizers see it on applicant records and completed-participant CSV exports; admins can access it through `GET /api/participants`. The pipeline also accepts the optional `student_member_id` CSV column.

## Pipeline

Run the six `PipelineStage` subclasses in order with `python -m pipeline.run`. Each stage records input count, output count, errors, status, and elapsed time.

| Stage | Input | Output |
| --- | --- | --- |
| Acquire | CSV text with `name` and `email`; optional `student_member_id` and `organization` columns | List of row dictionaries |
| Validate | Acquired rows | Rows with required fields, valid email, and a student/member ID of at most 100 characters; rejected row reasons are logged |
| Clean | Valid rows | Normalized `Participant` objects with duplicate email addresses removed |
| Process | Clean participants and seminar ID | `Certificate` objects with unique codes |
| Store | Processed certificates | New participant/certificate records persisted in SQLite |
| Serve | Stored certificates | Public certificate record dictionaries |

Email delivery runs after the pipeline, not as a pipeline stage. The admin Pipeline page displays the latest run and prior stage logs. See the [pipeline guide](./docs/pipeline.md).

## Course-topic map

| Course topic | File and function/class |
| --- | --- |
| Variables, data types, and arithmetic | `routes/common.py` — `parse_seminar`; `pipeline/run.py` — `_records_in`, `run_pipeline` |
| Strings and string methods | `models/participant.py` — `Participant.__init__`; `pipeline/stages.py` — `Validate.check` |
| `if` / `elif` / `else` | `routes/admin.py` — `change_participant` |
| `for`, `while`, `break`, and `continue` | `pipeline/stages.py` — `Clean.run`; `models/certificate.py` — `Certificate.issue` |
| Lists, tuples, and dictionaries | `pipeline/run.py` — `run_pipeline`; `models/participant.py` — `Participant.to_user_values`; `models/certificate.py` — `Certificate.to_record` |
| Functions and modules | `app.py` — `create_app`; packages under `routes/`, `pipeline/`, `models/`, and `services/` |
| Sets | `pipeline/stages.py` — `Clean.run`, `Process.run` |
| Custom exceptions and `try` / `except` / `else` / `finally` | `pipeline/stages.py` — `PipelineError`, `InvalidRowError`; `pipeline/run.py` — `run_pipeline` |
| File input/output | `pipeline/run.py` — CLI block reads `data/raw/participants.csv` |
| Justified recursion | `services/certificate.py` — `fit_size` shrinks certificate text to fit or reach its minimum size |
| Constructors, instance variables, methods, `_protected`, and `__private` members | `models/participant.py` — `Participant`; `models/certificate.py` — `Certificate` |
| Inheritance and polymorphism | `pipeline/stages.py` — `PipelineStage` and subclasses overriding `run` |

## RESTful API

All responses are JSON except the successful DELETE response, which is empty. Errors use `{"error": "..."}`. Admin-only requests return 401 when unauthenticated and 403 for a logged-in participant. The verification page calls `GET /api/certificates/<code>`.

| Method and path | Description | Request body | Sample success response | Required role |
| --- | --- | --- | --- | --- |
| GET `/api/seminars` | List seminars | None | `[{"id":1,"title":"Python Seminar 1","date":"2026-11-01","hours":4}]` | Public |
| GET `/api/seminars/<id>` | Get a seminar | None | `{"id":1,"title":"Python Seminar 1","date":"2026-11-01","hours":4}` | Public |
| POST `/api/seminars` | Create seminar | `{"title":"Python Seminar","date":"2026-12-01","hours":4}` | `{"id":21}` (201) | Admin |
| PUT `/api/seminars/<id>` | Update seminar | Same fields as POST; optional signatory name/title pairs | `{"id":1}` | Admin |
| DELETE `/api/seminars/<id>` | Delete seminar | None | Empty response (204) | Admin |
| GET `/api/certificates` | List certificates for admin management | None | `[{"code":"CERT-2026-SAMPLE01","name":"Juan dela Cruz","email":"participant1@example.com","title":"Python Seminar 1","date":"2026-11-01","hours":4}]` | Admin |
| GET `/api/certificates/<code>` | Public certificate verification; does not return email | None | `{"code":"CERT-2026-SAMPLE01","name":"Juan dela Cruz","title":"Python Seminar 1","date":"2026-11-01","hours":4}` | Public |
| GET `/api/participants` | List participant accounts | None | `[{"id":21,"name":"Juan dela Cruz","email":"participant1@example.com","student_member_id":"PSU-2042","role":"participant","active":1}]` | Admin |

POST/PUT fields are validated server-side. Unknown certificate/seminar IDs return 404; invalid seminar input returns 400.

### Postman collection

Import [postman/SertiPy.postman_collection.json](./postman/SertiPy.postman_collection.json) into Postman. In its **Variables** tab, set `baseUrl` to `http://127.0.0.1:8000` for local testing, or to `https://seminar-certificate-generator.onrender.com` for the deployed app (no trailing slash). Set the admin and participant emails and passwords to accounts available on that target. The local sample password is `Test1234!`; deployed passwords come from the Render seed configuration and may be different. Keep real passwords private and do not include them in a shared or exported collection.

Run requests in folder order. Folder 01 resets the Postman session and checks anonymous 401 responses. Folder 02 checks public seminar and certificate endpoints; send **List seminars** before **Get seminar by ID**. Folder 03 logs in as admin, checks admin-only lists and validation, then creates, reads, updates, and deletes a temporary seminar. Folder 04 switches to a participant and checks 403 responses. The login requests fetch the CSRF token, and Postman reuses the session cookie automatically. On Render, the first request may take longer while the free service wakes up. The CRUD requests change live data temporarily; run them against Render only if your team is authorized to create and delete a test seminar. Otherwise, skip those requests or use the local app.

## External APIs

| API | Link | Use | Key required |
| --- | --- | --- | --- |
| Brevo transactional email | [API reference](https://developers.brevo.com/reference/sendtransacemail) | Sends certificate PDFs and password setup links over HTTPS; SMTP is not used | Yes, `BREVO_API_KEY` and a verified `SENDER_EMAIL` |
| goQR QR code API | [API documentation](https://goqr.me/api/) | Returns QR image bytes embedded in generated certificates | No |

Both services are called by Python backend modules. Requests use timeouts and handle request failures. Tests mock HTTP calls with `unittest.mock.patch` and must not access the internet. Render blocks SMTP, so email uses Brevo's HTTPS API. Real Brevo delivery still requires verified credentials and an end-to-end send test.

## Installation and run

Run from the repository root in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip list
Copy-Item .env.example .env
python -m scripts.seed
python -m unittest discover -s tests -v
python -m pipeline.run
flask --app app run --port 8000 --debug
```

The local demo accounts include `admin1@example.com`, `participant1@example.com`, `organizer01@example.com`, and `microsoft.azure@example.com`, all with test-only password `Test1234!`. The sample organizers use reserved `example.com` addresses and each owns a verified organization profile with upcoming seminars. Do not reuse these credentials on a public deployment. The app seeds sample data on startup when the database needs it.

## Environment variables

Copy `.env.example` to `.env`. Never commit `.env` or real credentials.

| Variable | Purpose |
| --- | --- |
| `SECRET_KEY` | Flask session signing; required on Render |
| `SEED_ADMIN_PASSWORD` | Password for deployed sample admin accounts |
| `SEED_PARTICIPANT_PASSWORD` | Password for deployed sample participant and organizer accounts |
| `BREVO_API_KEY` | Brevo API credential |
| `SENDER_EMAIL` | Verified Brevo sender address |
| `PUBLIC_BASE_URL` | Public URL for password setup and certificate links; Render may provide `RENDER_EXTERNAL_URL` |
| `CONTACT_EMAIL` | Public support email |
| `SIGNATORY` | Optional fallback certificate signatory |

## Database setup and sample data

Run `python -m scripts.seed`. The database schema is created by [db.py](./db.py).

```mermaid
erDiagram
  USERS ||--o{ CERTIFICATES : receives
  SEMINARS ||--o{ CERTIFICATES : issues
  CERTIFICATES ||--o| DELIVERIES : delivery
  USERS ||--o{ PASSWORD_SETUP_TOKENS : owns
  USERS ||--o| PASSWORD_SETUP_LIMITS : throttles
  PIPELINE_RUNS {
    integer id
    string stage
    integer records_in
    integer records_out
    string status
    datetime ran_at
  }
```

Seeded sample counts:

| Table/data | Seed count |
| --- | ---: |
| Admin users | 20 |
| Participant users | 20 |
| Organizer users | 20 |
| Sample organizations | 20 |
| Organization-hosted seminars | 40 (2 per organization) |
| Unassigned sample seminars | 20 |
| Reference seminar examples | 2 |
| Local demo organization and seminar | 1 each (default local setup only) |
| Certificates | 20 |
| Delivery records | 20 |
| Pipeline stage-log records | 24 (4 runs x 6 stages) |
| Raw CSV participant rows | 23 |

All sample passwords are stored as hashes. Local test accounts use the credentials listed above; deployed organizer accounts use `SEED_PARTICIPANT_PASSWORD`. The sample CSV is [data/raw/participants.csv](./data/raw/participants.csv).

## Testing

Run the required suite:

```powershell
python -m unittest discover -s tests -v
```

The current source has 83 tests, including positive, negative, and boundary cases for every pipeline stage, model methods, custom exceptions, API status and JSON behavior, and mocked external calls.

The main-branch screenshot below shows the latest recorded run of **83 tests passing in 39.139 seconds**:

![Main-branch test run showing 83 tests and OK](./docs/test-results.png)

The result summary is also available in [docs/test-results.txt](./docs/test-results.txt). Run times vary between executions.

The AI-slop branch screenshot records 11 passing tests:

![AI-slop test run](./docs/ai-slop-test-results.png)

## Deployment

The [Render Blueprint](./render.yaml) uses `pip install -r requirements.txt` and `gunicorn app:app`. Configure every variable listed in `.env.example` in Render. The free service can sleep while idle; allow time for its first request to wake. Render's free filesystem is ephemeral, so SQLite data can be lost on restart or redeploy. SMTP is unavailable on the target, so the app uses Brevo HTTPS. The server seeds demo data when needed.

The live URL above was checked, but the latest workspace changes are not yet confirmed deployed. Before submission, test the deployed API, seed counts, complete admin/participant workflow, certificate download and verification, and real Brevo sending.

## AI Slop vs. engineered version

The earlier draft is preserved on `ai-slop` and must never be deployed. The `/compare` page contains before-and-after screenshots for five pages. The recorded branch-specific results are 11 passing tests on `ai-slop` and 83 passing tests in the latest run on the engineered version. These are different test suites; no common suite has yet been run against both versions, so do not claim specific test failures in `ai-slop` without that comparison.

| Area | AI draft | Engineered version |
| --- | --- | --- |
| Code structure | Generic stages and dictionaries | `PipelineStage` inheritance and domain models |
| Readability | Mixed responsibilities and legacy fields | Named stages, modules, and domain objects |
| Validation | Limited server-side checks | Seminar validation and pipeline row checks |
| Error handling | Limited exception coverage | Failed stages logged; unexpected errors re-raised |
| Security | Basic session behavior | Parameterized SQL, password hashes, CSRF, and role checks |
| Accessibility | Basic markup | Labels, status roles, and keyboard-friendly controls |
| Responsiveness | Less consistent layouts | Mobile breakpoints for tables and screenshot pairs |
| Performance | Repeated uncached work | Cached QR fetches and focused database queries |
| Tests | 11 tests passed in its branch-specific suite | 83 tests passed in 39.139 seconds in the latest recorded run |
| Documentation | Minimal | README, pipeline guide, architecture page, and compare page |

## AI usage disclosure

- Claude was used for initial code drafting and review.
- GitHub Copilot was used for implementation assistance and documentation checks.
- Group members reviewed and tested generated changes before accepting them.

## Contributors

| Member | GitHub username | Contribution area |
| --- | --- | --- |
| Ian Gabriel S. Derilo | [`a-little-verde-told-me`](https://github.com/a-little-verde-told-me) | Pipeline stages, certificate generation, and related tests |
| Jasmine L. Santos | [`Jashie-01`](https://github.com/Jashie-01) | Flask routes, API behavior, and data management |
| Yasmien G. De Guzman | [`Asmir2004`](https://github.com/Asmir2004) | Templates, responsive styling, and project documentation |
