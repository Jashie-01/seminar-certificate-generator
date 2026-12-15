"""Certificate email through the Brevo web API."""

import base64, os
from html import escape
import requests
from services.certificate import (
    default_signatories,
    make_pdf,
    signatories_from_record,
)
from services.signatures import signature_images_for_signatories


def _button_link(label, url):
    safe_label = escape(label)
    safe_url = escape(url, quote=True)
    return (
        '<table role="presentation" width="100%" cellpadding="0" '
        'cellspacing="0" border="0"><tr><td align="center" '
        'style="padding:8px 0 20px;">'
        f'<a href="{safe_url}" style="display:inline-block;'
        'background-color:#2356FF;color:#ffffff;padding:14px 24px;'
        'border-radius:6px;text-decoration:none;font-family:Arial,sans-serif;'
        f'font-size:16px;font-weight:bold;">{safe_label}</a>'
        "</td></tr></table>"
    )


def _email_url_fallback(url):
    safe_url = escape(url, quote=True)
    return (
        '<p style="margin:0 0 20px;font-size:14px;line-height:1.6;'
        'color:#4b5563;">Button not working? Copy and paste this link:<br>'
        f'<a href="{safe_url}" style="color:#2356FF;word-break:break-all;">'
        f"{safe_url}</a></p>"
    )


def _email_layout(content):
    return (
        '<html><body style="margin:0;padding:0;background-color:#ffffff;'
        'font-family:Arial,sans-serif;font-size:16px;line-height:1.65;'
        'color:#202124;">'
        '<table role="presentation" width="100%" cellpadding="0" '
        'cellspacing="0" border="0"><tr><td align="center" '
        'style="padding:24px 16px;">'
        '<table role="presentation" width="100%" cellpadding="0" '
        'cellspacing="0" border="0" style="max-width:600px;"><tr><td>'
        f"{content}"
        "</td></tr></table></td></tr></table></body></html>"
    )


def deliver(con, cert_id, sandbox, base_url):
    c = con.execute(
        """SELECT c.code,u.name,u.email,s.title,s.date,s.template,
        s.signatory1_name,s.signatory1_title,s.signatory2_name,s.signatory2_title
        FROM certificates c
        JOIN users u ON u.id=c.user_id JOIN seminars s ON s.id=c.seminar_id WHERE c.id=?""",
        (cert_id,),
    ).fetchone()
    status, reason = ("Simulated" if sandbox else "Sent"), ""
    if c["email"].endswith(".invalid"):
        status, reason = "Failed", "Invalid recipient address"
    elif not sandbox:
        try:
            signatories = signatories_from_record(c) or default_signatories()
            pdf = make_pdf(
                c["name"],
                c["title"],
                c["date"],
                c["code"],
                f"{base_url}verify?code={c['code']}",
                c["template"],
                c["email"],
                signatories=signatories,
                signature_pngs=signature_images_for_signatories(con, signatories),
            )
            site_url = base_url.rstrip("/")
            setup_url = f"{site_url}/password-setup"
            login_url = f"{site_url}/login"
            requests.post(
                "https://api.brevo.com/v3/smtp/email",
                timeout=10,
                headers={"api-key": os.getenv("BREVO_API_KEY", "")},
                json={
                    "sender": {"email": os.getenv("SENDER_EMAIL"), "name": "SertiPy"},
                    "to": [{"email": c["email"]}],
                    "subject": f"Your certificate: {c['title']}",
                    "textContent": (
                        f"Hi {c['name']}, your certificate is attached.\n\n"
                        "Your participant account is ready. To set or reset your "
                        "password and view your certificates, visit:\n"
                        f"{site_url}/password-setup\n"
                        "Enter this email address to receive a secure, one-time "
                        "password setup link. It expires in 24 hours.\n\n"
                        "If you already have a password, log in here:\n"
                        f"{login_url}"
                    ),
                    "htmlContent": _email_layout(
                        f'<p style="margin:0 0 16px;">Hi {escape(c["name"])}, '
                        "your certificate is attached.</p>"
                        '<p style="margin:0 0 8px;">Your participant account is '
                        "ready. Set or reset your password to view your "
                        "certificates. Use the same email address you received "
                        "this message at to request a secure, one-time setup "
                        "link. It expires in 24 hours:</p>"
                        f'{_button_link("Set or reset password", setup_url)}'
                        f"{_email_url_fallback(setup_url)}"
                        '<p style="margin:24px 0 8px;">Already have a password? '
                        "Log in to your account:</p>"
                        f'{_button_link("Log in", login_url)}'
                        f"{_email_url_fallback(login_url)}"
                    ),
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
                "htmlContent": _email_layout(
                    f'<p style="margin:0 0 8px;">Hi {escape(name)}, set your '
                    "SertiPy password using this one-time link:</p>"
                    f'{_button_link("Set your password", setup_url)}'
                    f"{_email_url_fallback(setup_url)}"
                    '<p style="margin:0;font-size:14px;color:#4b5563;">'
                    "This link expires in 24 hours.</p>"
                ),
            },
        ).raise_for_status()
    except requests.RequestException as exc:
        return "Failed", str(exc)[:120]
    return "Sent", ""
