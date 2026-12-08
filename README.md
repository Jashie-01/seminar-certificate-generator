# SertiPy
Batch seminar certificates with verification.

## Run
    python -m venv .venv
    .venv\Scripts\activate        (macOS/Linux: source .venv/bin/activate)
    pip install -r requirements.txt
    python -m unittest discover -s tests -v
    flask --app app run --debug

Test logins: admin1@example.com or participant1@example.com, password Test1234!
Render: build `pip install -r requirements.txt`, start `gunicorn app:app`, set SECRET_KEY.

## Suggested ownership (review, test and commit your own part)
- Member A: pipeline/, services/, data/
- Member B: app.py, routes/, db.py, scripts/
- Member C: templates/, static/, docs/, README.md

## Not built yet
Participant event sign-up, architecture and Compare pages, AI slop version, full 17-section README, full test coverage. Seminars are free.

## AI usage
First version of the code generated with Claude (Anthropic).
