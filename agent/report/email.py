from __future__ import annotations
import os
import smtplib
from email.mime.text import MIMEText

def send_email(smtp_host: str, smtp_port: int, smtp_user: str, to_addr: str, from_addr: str, subject: str, body: str) -> None:
    password = os.environ.get("SMTP_PASSWORD")
    if not password:
        raise RuntimeError("SMTP_PASSWORD env var not set (put it in .env).")
    msg = MIMEText(body, "plain", "utf-8")
    msg["Subject"] = subject
    msg["From"] = from_addr
    msg["To"] = to_addr

    with smtplib.SMTP(smtp_host, smtp_port) as server:
        server.starttls()
        server.login(smtp_user, password)
        server.sendmail(from_addr, [to_addr], msg.as_string())
