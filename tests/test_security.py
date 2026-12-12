import ssl
import unittest
from unittest import mock

from spend.mail import credentials as creds_module
from spend.mail.credentials import ImapCredentials, ImapCredentialVerifier, open_imap
from spend.mail.pdf import MAX_PDF_BYTES, PypdfTextExtractor


class ImapTlsTest(unittest.TestCase):
    def test_gmail_certificate_and_hostname_are_verified(self):
        with mock.patch.object(creds_module.imaplib, "IMAP4_SSL") as imap:
            open_imap("imap.gmail.com", 993, 5)
        context = imap.call_args.kwargs["ssl_context"]
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)

    def test_verifier_uses_the_verified_connection(self):
        with mock.patch.object(creds_module, "open_imap") as opener:
            ImapCredentialVerifier().verify(ImapCredentials("me@example.com", "abcdefghijklmnop"))
        opener.assert_called_once()


class PdfLimitTest(unittest.TestCase):
    def test_oversized_pdf_is_skipped_without_parsing(self):
        extractor = PypdfTextExtractor()
        with mock.patch.object(extractor, "_with_pypdf") as parse:
            self.assertEqual(extractor.extract(b"%PDF-" + b"0" * MAX_PDF_BYTES), "")
        parse.assert_not_called()


if __name__ == "__main__":
    unittest.main()
