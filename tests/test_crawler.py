import os
import tempfile
import unittest
from datetime import datetime
from typing import Dict, List, Optional

from spend.config import Settings
from spend.container import build_workspace
from spend.domain.models import MailHeader
from spend.mail.decoder import MessageDecoder
from spend.mail.pdf import NullPdfTextExtractor
from spend.mail.source import MailboxInfo, MailSource
from tests.helpers import raw_email


class FakeMailSource(MailSource):
    """In-memory mailbox: {uid: raw bytes}."""

    def __init__(self, mails: Dict[int, bytes]):
        self.mails = dict(mails)
        self.downloaded: List[int] = []
        self._decoder = MessageDecoder(NullPdfTextExtractor())

    def open(self) -> MailboxInfo:
        return MailboxInfo("me@example.com", "All Mail", 7)

    def close(self) -> None:
        pass

    def search_uids(self, since=None) -> List[int]:
        return sorted(self.mails)

    def uids_above(self, uid: int) -> List[int]:
        return [u for u in sorted(self.mails) if u > uid]

    def fetch_headers(self, uids) -> List[MailHeader]:
        result = []
        for uid in uids:
            msg = self._decoder.decode(uid, self.mails[uid])
            result.append(MailHeader(uid, msg.subject, msg.sender, False))
        return result

    def fetch_raw(self, uids) -> Dict[int, bytes]:
        self.downloaded.extend(uids)
        return {u: self.mails[u] for u in uids}


def flipkart(order: str, amount: int, day: int) -> bytes:
    return raw_email(
        subject=f"Order Confirmation - Your Order with Flipkart.com [{order}] has been successfully placed!",
        sender='"Flipkart.com" <noreply@flipkart.com>',
        body=f"1. Book {order} (Estimated Shipment Date: Jan 23, Ordered Quantity: 1, "
             f"Price/ Unit: Rs. {amount}, Sub Total: Rs. {amount}) Total Amount: Rs. {amount}",
        sent_at=datetime(2014, 1, day, 10, 0), message_id=f"<{order}@test>")


def promo(day: int) -> bytes:
    return raw_email("Big Billion Deals are LIVE!", "Flipkart <no-reply@ncp.flipkart.com>",
                     "Up to 80% off", sent_at=datetime(2020, 1, day))


class MailboxCrawlerTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.mails = {1: flipkart("OD40120000001", 179, 20), 2: promo(1),
                      3: flipkart("OD40120000002", 649, 22), 4: promo(2),
                      5: flipkart("OD40120000003", 349, 25)}
        self.source = FakeMailSource(self.mails)
        self.services = self._services(self.source)

    def tearDown(self):
        self.dir.cleanup()

    def _services(self, source: MailSource, data_dir: Optional[str] = None):
        settings = Settings(data_dir=data_dir or self.dir.name, header_batch=2)
        return build_workspace(settings, "user-1", source)

    def _crawler(self, services):
        return services.sync._crawler   # the crawler the service would run

    def test_full_backfill_reads_every_receipt_and_skips_promos(self):
        crawler = self._crawler(self.services)
        crawler.check_new_mail()
        while crawler.backfill_step():
            pass
        stored = self.services.repository.all()
        self.assertEqual([t.order_id for t in stored], ["OD40120000001", "OD40120000002", "OD40120000003"])
        self.assertEqual([t.amount for t in stored], [179, 649, 349])
        self.assertNotIn(2, self.source.downloaded)   # promos are never downloaded
        self.assertTrue(crawler.progress().done)
        self.assertEqual(crawler.progress().emails_read, 5)
        self.assertTrue(os.path.exists(os.path.join(self.dir.name, "users", "user-1", "spend.db")))

    def test_new_mail_is_picked_up(self):
        crawler = self._crawler(self.services)
        crawler.check_new_mail()
        while crawler.backfill_step():
            pass
        self.source.mails[9] = flipkart("OD40120000009", 999, 28)
        added, more = crawler.check_new_mail()
        self.assertEqual((added, more), (1, False))
        self.assertEqual(self.services.repository.count(), 4)

    def test_resumes_after_restart(self):
        crawler = self._crawler(self.services)
        crawler.check_new_mail()
        crawler.backfill_step()                   # reads UIDs 4-5 only
        self.assertEqual(self.services.repository.count(), 1)

        restarted = self._services(FakeMailSource(self.mails))
        crawler2 = self._crawler(restarted)
        while crawler2.backfill_step():
            pass
        self.assertEqual(restarted.repository.count(), 3)


if __name__ == "__main__":
    unittest.main()
