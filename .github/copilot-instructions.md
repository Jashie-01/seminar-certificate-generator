You are helping a 3-member BSIT group finish an ELEC4 (Python) case study at Pangasinan State University. Read all of this, reply with a short summary of the project and the rules, then wait for my task. Do not change any files yet.

PROJECT
SertiPy: Seminar Certificate Generator and Mail-Merge Automation (case CS-20). Organizers (the "admin" role) upload a participant CSV, and the system validates and cleans it, then creates PDF certificates with unique codes and QR codes, emails them, and logs delivery with a resend queue. Participants log in, see and download their certificates, and anyone can verify a code on a public page. Seminars are FREE: the group decided not to build payments.

STACK AND RULES (from the course requirements)
- Backend, data processing and tests must be Python only. No Node.js.
- Flask, SQLite, fpdf2, requests, python-dotenv. Frontend is plain HTML, CSS and small JavaScript in templates/ and static/. No JS frameworks.
- Tests use unittest only, not pytest. Run: python -m unittest discover -s tests -v
- Mock external calls with unittest.mock.patch. Tests must never use the internet.
- Never commit secrets. Keys go in .env, and the variable names go in .env.example.
- Deploy target: Render free tier, which has no persistent disk and blocks SMTP ports. Email uses the Brevo HTTP API. QR codes use goQR.
- Colors: blue #2356FF for links and participant controls; the landing page uses a white translucent header, light-neutral hero, warm yellow #F2C14E accents, and dark footer. Authenticated pages retain the blue header, navigation, and footer. Use self-hosted Inter across the UI and generated certificates. Layout follows a 60:30:10 ratio (light neutral, navy, accent).
- Keep the folder separation: app.py, routes/, pipeline/, services/, models/, templates/, static/, tests/, scripts/, data/, docs/.

REQUIRED COURSE TOPICS (each must appear in real code and be listed in the README with file and function)
variables, data types and arithmetic; strings and string methods; if/elif/else; for and while loops with break and continue; lists, tuples, dictionaries; functions and modules; sets; custom exceptions with try/except/else/finally; file input/output; one justified use of recursion; classes with constructors, instance variables, methods and _protected/__private members; inheritance and polymorphism (base PipelineStage class with subclasses that override run()).

PIPELINE
Acquire, Validate, Clean, Process, Store, then Serve. Each stage is its own class in pipeline/ and is run in order from pipeline/run.py (python -m pipeline.run), logging records in, records out, errors and time for each stage.

REQUIRED DELIVERABLES (the AI should keep these in mind)
- Deployed on Render, with 20 or more sample users per role (admin and participant) and 20 or more records in every main table, loaded by python -m scripts.seed.
- REST API under /api with JSON, correct status codes, validation, a consistent {"error": "..."} format, and an endpoint table in the README.
- Pipeline page in the app plus a Mermaid diagram in README.md and docs/pipeline.md.
- Architecture page in the app and docs/architecture.html.
- Compare page: AI slop vs. engineered version, with screenshots, a comparison table, and tests run against both versions. The slop version lives only in the ai-slop branch and is never deployed.
- Tests: one positive, one negative and one boundary case per pipeline stage; class methods; assertRaises for every custom exception; API tests with the Flask test client; mocked external APIs.
- README with every required section, the AI tools used, the installed modules, and a table showing where each course topic is used.
- Edit and delete must work in the UI.

CURRENT STATE
Done: login and registration, CSV import through the pipeline, PDF certificates with QR, a public verification page, admin pages (events, participants, generator, delivery logs with resend, pipeline runs), a participant dashboard, seminar API, and 11 passing tests.
Missing or weak: the models/ package with OOP domain classes, the Architecture page, the Compare page and ai-slop comparison, real Brevo email testing, a "set your password" link for imported participants, the full README, test-results.txt, and Render deployment.

HOW TO WORK
- Make small, focused changes. Never rewrite the whole project or rename files without asking.
- Match the existing code style, and add short comments in plain English. Every member must be able to explain every line during the defense.
- Keep all UI changes mobile responsive. When modifying or adding a page, component, or style, consider narrow-screen layouts and verify the result at mobile and desktop widths.
- Validate all input on the server, use parameterized SQL, and handle errors with friendly messages.
- After each change, run the unit tests and tell me the result.
- If the requirements conflict with something I ask for, tell me before proceeding.