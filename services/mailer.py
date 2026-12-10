"""Certificate email through the Brevo web API."""

import base64, os
import requests
from services.certificate import make_pdf


def deliver(con, cert_id, sandbox, base_url):
    c = con.execute(
        """SELECT c.code,u.name,u.email,s.title,s.date,s.template FROM certificates c
        JOIN users u ON u.id=c.user_id JOIN seminars s ON s.id=c.seminar_id WHERE c.id=?""",
        (cert_id,),
    ).fetchone()
    status, reason = ("Simulated" if sandbox else "Sent"), ""
    if c["email"].endswith(".invalid"):
        status, reason = "Failed", "Invalid recipient address"
    elif not sandbox:
        try:
            pdf = make_pdf(
                c["name"],
                c["title"],
                c["date"],
                c["code"],
                f"{base_url}verify?code={c['code']}",
                c["template"],
                c["email"],
            )
            requests.post(
                "https://api.brevo.com/v3/smtp/email",
                timeout=10,
                headers={"api-key": os.getenv("BREVO_API_KEY", "")},
                json={
                    "sender": {"email": os.getenv("SENDER_EMAIL"), "name": "SertiPy"},
                    "to": [{"email": c["email"]}],
                    "subject": f"Your certificate: {c['title']}",
                    "textContent": f"Hi {c['name']}, your certificate is attached.",
                    "attachment": [
                        {
                            "name": f"{c['code']}.pdf",
                            "content": base64.b64encode(pdf).decode(),
                        }
                    ],
                },
            ).raise_for_status()
        except requests.RequestException as exc:
            status, reason = "Failed", str(exc)[:120]
    con.execute(
        "INSERT OR REPLACE INTO deliveries(certificate_id,status,reason) VALUES(?,?,?)",
        (cert_id, status, reason),
    )
    con.commit()
    return status


def send_password_setup(email, name, setup_url, sandbox=False):
    if sandbox:
        return "Simulated", "Sandbox email delivery is enabled."

    api_key, sender = os.getenv("BREVO_API_KEY"), os.getenv("SENDER_EMAIL")
    if not api_key or not sender:
        return "Failed", "Configure BREVO_API_KEY and SENDER_EMAIL to send email."

    try:
        requests.post(
            "https://api.brevo.com/v3/smtp/email",
            timeout=10,
            headers={"api-key": api_key},
            json={
                "sender": {"email": sender, "name": "SertiPy"},
                "to": [{"email": email}],
                "subject": "Set your SertiPy password",
                "textContent": (
                    f"Hi {name}, set your password using this one-time link: "
                    f"{setup_url}\nThe link expires in 24 hours."
                ),
            },
        ).raise_for_status()
    except requests.RequestException as exc:
        return "Failed", str(exc)[:120]
    return "Sent", ""
