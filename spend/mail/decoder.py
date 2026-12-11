"""Raw RFC 822 bytes -> MailMessage (decoded subject, body text, PDF text)."""

from __future__ import annotations

import email
import html
import re
from datetime import datetime
from email.header import decode_header
from email.message import Message
from email.utils import parsedate_to_datetime
from typing import List, Tuple

from spend.domain.models import MailMessage
from spend.mail.pdf import PdfTextExtractor


def decode_header_value(value) -> str:
    if not value:
        return ""
    parts = []
    for text, charset in decode_header(str(value)):
        if isinstance(text, bytes):
            try:
                parts.append(text.decode(charset or "utf-8", errors="replace"))
            except LookupError:
                parts.append(text.decode("utf-8", errors="replace"))
        else:
            parts.append(text)
    return re.sub(r"\s+", " ", "".join(parts)).strip()


def strip_html(text: str) -> str:
    text = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", text)
    text = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h\d)>", "\n", text)
    return re.sub(r"(?s)<[^>]+>", " ", text)


def clean_text(text: str) -> str:
    text = html.unescape(text)
    text = re.sub(r"<?https?://[^\s>]+>?", " ", text)   # links never carry receipt data
    text = re.sub(r"[​-‏­͏﻿]", " ", text)
    text = re.sub(r"[ \t\r\f\v\xa0]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n", text).strip()


class MessageDecoder:
    MIN_PLAIN_WORDS = 40   # shorter plain parts are stubs like "view this in a browser"

    def __init__(self, pdf_extractor: PdfTextExtractor):
        self._pdf = pdf_extractor

    def decode(self, uid: int, raw: bytes) -> MailMessage:
        msg = email.message_from_bytes(raw)
        body, pdf = self._parts(msg)
        return MailMessage(
            uid=uid,
            message_id=decode_header_value(msg.get("Message-ID")),
            subject=decode_header_value(msg.get("Subject")),
            sender=decode_header_value(msg.get("From")),
            sent_at=self._sent_at(msg),
            body_text=body,
            pdf_text=pdf,
        )

    @staticmethod
    def _sent_at(msg: Message) -> datetime:
        try:
            moment = parsedate_to_datetime(msg.get("Date"))
        except (TypeError, ValueError, IndexError):
            return datetime.now()
        if moment.tzinfo is not None:
            moment = moment.astimezone().replace(tzinfo=None)
        return moment

    def _parts(self, msg: Message) -> Tuple[str, str]:
        plain: List[str] = []
        html_texts: List[str] = []
        pdfs: List[str] = []
        for part in (msg.walk() if msg.is_multipart() else [msg]):
            if part.is_multipart():
                continue
            payload = part.get_payload(decode=True)
            if not payload:
                continue
            ctype = (part.get_content_type() or "").lower()
            is_attachment = "attachment" in str(part.get("Content-Disposition") or "").lower()
            if self._is_pdf(part, ctype, payload):
                pdfs.append(self._pdf.extract(payload))
            elif ctype == "text/html":
                html_texts.append(strip_html(self._decode(part, payload)))
            elif ctype == "text/plain" or (ctype.startswith("text/") and is_attachment):
                plain.append(self._decode(part, payload))
        return clean_text(self._choose_body(plain, html_texts)), clean_text("\n".join(p for p in pdfs if p))

    @classmethod
    def _choose_body(cls, plain: List[str], html_texts: List[str]) -> str:
        """Receipts usually send the same content twice (text/plain and text/html).
        Joining both would list every item twice, so pick one: the plain version
        when it is a real body (it is laid out for reading), otherwise the HTML."""
        plain_text = "\n".join(plain)
        if len(plain_text.split()) >= cls.MIN_PLAIN_WORDS or not html_texts:
            return plain_text
        return "\n".join(html_texts)

    @staticmethod
    def _decode(part: Message, payload: bytes) -> str:
        charset = part.get_content_charset() or "utf-8"
        try:
            return payload.decode(charset, errors="replace")
        except LookupError:
            return payload.decode("utf-8", errors="replace")

    @staticmethod
    def _is_pdf(part: Message, ctype: str, payload: bytes) -> bool:
        if ctype in ("application/pdf", "application/x-pdf"):
            return True
        filename = decode_header_value(part.get_filename() or "").lower()
        return filename.endswith(".pdf") or payload[:5] == b"%PDF-"
