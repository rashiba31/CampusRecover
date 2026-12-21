import smtplib
from email.message import EmailMessage
from flask import current_app
from extensions import db
from models import Notification, User


def create_notification(
    user_id: int,
    title: str,
    message: str,
    notif_type: str = "system",
    related_entity_type: str = None,
    related_entity_id: int = None,
    send_email: bool = True,
) -> Notification:
    notif = Notification(
        user_id=user_id,
        title=title[:160],
        message=message,
        type=notif_type,
        related_entity_type=related_entity_type,
        related_entity_id=related_entity_id,
        is_read=False,
    )
    db.session.add(notif)

    if send_email:
        try:
            _maybe_send_email(user_id, title, message)
        except Exception:
            # Never break transactional workflows if optional SMTP isn't configured
            pass

    return notif


def _maybe_send_email(user_id: int, subject: str, body: str) -> None:
    if not current_app or not current_app.config.get("MAIL_ENABLED"):
        return
    user = db.session.get(User, user_id)
    if not user or not user.email:
        return

    server_host = current_app.config.get("MAIL_SERVER")
    server_port = current_app.config.get("MAIL_PORT", 587)
    username = current_app.config.get("MAIL_USERNAME")
    password = current_app.config.get("MAIL_PASSWORD")
    sender = current_app.config.get("MAIL_DEFAULT_SENDER", "noreply@campus.edu")
    use_tls = current_app.config.get("MAIL_USE_TLS", True)

    if not server_host or not username:
        return

    msg = EmailMessage()
    msg["Subject"] = f"[Campus Lost & Found] {subject}"
    msg["From"] = sender
    msg["To"] = user.email
    msg.set_content(body)

    with smtplib.SMTP(server_host, server_port, timeout=5) as smtp:
        if use_tls:
            smtp.starttls()
        if password:
            smtp.login(username, password)
        smtp.send_message(msg)
