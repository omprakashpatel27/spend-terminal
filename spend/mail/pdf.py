"""PDF -> text. Behind an interface so another library can be swapped in."""

from __future__ import annotations

import io
from abc import ABC, abstractmethod


class PdfTextExtractor(ABC):
    @abstractmethod
    def extract(self, data: bytes) -> str:
        ...


MAX_PDF_BYTES = 5 * 1024 * 1024   # receipts are small; anything bigger is skipped
MAX_PDF_PAGES = 20                # a hostile attachment can't make us parse thousands of pages


class PypdfTextExtractor(PdfTextExtractor):
    """Uses pypdf (or PyPDF2), falling back to pdfminer when no text comes out.
    Returns "" when no PDF library is installed, the file cannot be read, or it
    is larger than a receipt could plausibly be."""

    def extract(self, data: bytes) -> str:
        if not data or len(data) > MAX_PDF_BYTES:
            return ""
        text = self._with_pypdf(data)
        if not text.strip():
            text = self._with_pdfminer(data)
        return text

    @staticmethod
    def _with_pypdf(data: bytes) -> str:
        try:
            from pypdf import PdfReader
        except ImportError:
            try:
                from PyPDF2 import PdfReader  # type: ignore
            except ImportError:
                return ""
        try:
            reader = PdfReader(io.BytesIO(data))
            if getattr(reader, "is_encrypted", False):
                try:
                    reader.decrypt("")
                except Exception:
                    pass
            pages = reader.pages[:MAX_PDF_PAGES]
            return "\n".join((page.extract_text() or "") for page in pages)
        except Exception:
            return ""

    @staticmethod
    def _with_pdfminer(data: bytes) -> str:
        try:
            from pdfminer.high_level import extract_text
            return extract_text(io.BytesIO(data), maxpages=MAX_PDF_PAGES) or ""
        except Exception:
            return ""


class NullPdfTextExtractor(PdfTextExtractor):
    def extract(self, data: bytes) -> str:
        return ""
