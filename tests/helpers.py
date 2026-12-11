"""Builders for test emails. All names, addresses and numbers are made up."""

from datetime import datetime
from email.message import EmailMessage
from email.utils import format_datetime

from spend.domain.models import MailMessage


def message(body: str, subject: str = "Your order", sender: str = "Shop <orders@shop.example>",
            pdf: str = "", sent_at: datetime = datetime(2025, 3, 1, 12, 30), uid: int = 1,
            message_id: str = "") -> MailMessage:
    return MailMessage(uid=uid, message_id=message_id or f"<{uid}@test>", subject=subject,
                       sender=sender, sent_at=sent_at, body_text=body, pdf_text=pdf)


def raw_email(subject: str, sender: str, body: str, sent_at: datetime = datetime(2025, 3, 1, 12, 30),
              html: bool = False, pdf_bytes: bytes = b"", message_id: str = "") -> bytes:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = "me@example.com"
    msg["Date"] = format_datetime(sent_at.astimezone())
    msg["Message-ID"] = message_id or f"<{abs(hash((subject, sent_at)))}@test>"
    if html:
        msg.set_content(body, subtype="html")
    else:
        msg.set_content(body)
    if pdf_bytes:
        msg.add_attachment(pdf_bytes, maintype="application", subtype="pdf", filename="invoice.pdf")
    return msg.as_bytes()
