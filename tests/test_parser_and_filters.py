import unittest
from datetime import datetime

from spend.container import build_parser
from spend.domain.merchants import default_catalog
from spend.domain.models import AmountSource, MailHeader
from spend.parsing.classifier import MerchantClassifier
from spend.parsing.filters import CandidateSelector, ReceiptSubjectPolicy, UnknownMerchantPolicy
from spend.parsing.order_id import OrderIdExtractor
from spend.parsing.vendor import VendorExtractor
from tests.helpers import message


class ClassifierTest(unittest.TestCase):
    def setUp(self):
        self.classify = MerchantClassifier(default_catalog()).classify

    def test_by_sender_subdomain(self):
        self.assertEqual(self.classify("Order placed", "F <no-reply@ncp.flipkart.com>").name, "Flipkart")

    def test_subject_rule_beats_domain(self):
        self.assertEqual(self.classify("Your Instamart order", "S <noreply@swiggy.in>").name, "Instamart")

    def test_brand_only_with_pdf(self):
        sender = "Store <billing@store.example>"
        self.assertIsNone(self.classify("Your Zomato invoice", sender, has_pdf=False))
        self.assertEqual(self.classify("Your Zomato invoice", sender, has_pdf=True).name, "Zomato")

    def test_unknown(self):
        self.assertIsNone(self.classify("Invoice", "Gym <billing@gym.example>"))


class SubjectPolicyTest(unittest.TestCase):
    def setUp(self):
        self.accepts = ReceiptSubjectPolicy().accepts

    def test_receipts(self):
        self.assertTrue(self.accepts("Your order with Flipkart.com has been successfully placed", False))
        self.assertTrue(self.accepts("Your Thursday morning trip with Uber", False))

    def test_marketing_and_refunds(self):
        self.assertFalse(self.accepts("Curtain Raiser Deals are LIVE!", False))
        self.assertFalse(self.accepts("Buy Now, Pay Later. So why not?", False))
        self.assertFalse(self.accepts("Refund processed for your order", True))

    def test_pdf_outweighs_salesy_subject(self):
        self.assertTrue(self.accepts("Thanks! Here is 10% off your next order", True))


class CandidateSelectorTest(unittest.TestCase):
    def test_unknown_senders_toggle(self):
        catalog = default_catalog()
        header = MailHeader(1, "Payment receipt", "Gym <billing@gym.example>", False)
        for include, expected in ((True, True), (False, False)):
            selector = CandidateSelector(MerchantClassifier(catalog), ReceiptSubjectPolicy(),
                                         UnknownMerchantPolicy(), include)
            self.assertEqual(selector.is_candidate(header), expected)


class UnknownMerchantPolicyTest(unittest.TestCase):
    def test_only_clear_receipts(self):
        allows = UnknownMerchantPolicy().subject_allows
        self.assertTrue(allows("Your receipt from Example Labs #2484"))
        self.assertTrue(allows("SmartBus Ticket-PNR - IC100000000001"))
        self.assertFalse(allows("Payment of Dividend for the financial year 2025-26"))
        self.assertFalse(allows("Pay for 15 Years, Get 100% Premiums Back!"))
        self.assertFalse(allows("Your Everanta order is out for delivery!"))


class OrderIdAndVendorTest(unittest.TestCase):
    def test_order_ids(self):
        extract = OrderIdExtractor().extract
        self.assertEqual(extract(message("x", subject="Order Confirmation [OD10000000001]")), "OD10000000001")
        self.assertEqual(extract(message("Order # 402-1234567-7654321")), "402-1234567-7654321")
        self.assertEqual(extract(message("Order No: EXN-0001-2025")), "EXN-0001-2025")
        self.assertEqual(extract(message("PNR/Booking Ref.: ABC12X Status")), "ABC12X")
        self.assertEqual(extract(message("Order Number Details below")), "")

    def test_vendors(self):
        extract = VendorExtractor().extract
        self.assertEqual(extract(message("x", subject="Your Zomato order from Burrito Place")), "Burrito Place")
        self.assertEqual(extract(message("x", pdf="GSTIN: X Restaurant Name: Hotel Example\nCustomer")),
                         "Hotel Example")
        self.assertEqual(extract(message("Seller: WS Retail ------ Item (s)")), "WS Retail")


class ReceiptParserTest(unittest.TestCase):
    def setUp(self):
        self.parse = build_parser(default_catalog(), include_unknown=True).parse

    def test_flipkart_order(self):
        tx = self.parse(message(
            "Seller: WS Retail ----- 1. The Example Book (Estimated Shipment Date: Jan 23, 2014, "
            "Ordered Quantity: 1, Price/ Unit: Rs. 139, Delivery Charge + Rs. 40, Sub Total: Rs. 179) "
            "----- Total Amount: Rs. 179",
            subject="Order Confirmation - Your Order with Flipkart.com [OD10000000002] has been "
                    "successfully placed!",
            sender='"Flipkart.com" <noreply@flipkart.com>',
            sent_at=datetime(2014, 1, 20, 18, 0)))
        self.assertEqual((tx.merchant, tx.section, tx.amount, tx.order_id, tx.vendor),
                         ("Flipkart", "Shopping", 179, "OD10000000002", "WS Retail"))
        self.assertEqual(tx.items[0].name, "The Example Book")
        self.assertEqual(tx.paid_at, datetime(2014, 1, 20, 18, 0))
        self.assertEqual(tx.amount_source, AmountSource.TOTAL_LABEL)

    def test_uber_marketing_is_rejected(self):
        self.assertIsNone(self.parse(message("Total ₹100", subject="Your Uber receipt offer",
                                             sender="Uber <uber@uber.com>")))

    def test_unknown_sender_needs_body_amount(self):
        gym = "Gym <billing@gym.example>"
        self.assertEqual(self.parse(message("Amount paid: ₹1,500", subject="Payment receipt",
                                            sender=gym)).merchant, "Gym")
        self.assertIsNone(self.parse(message("See attached", subject="Payment receipt", sender=gym,
                                             pdf="Grand Total 1500")))

    def test_bank_alert_is_noise(self):
        self.assertIsNone(self.parse(message("Amount paid ₹500 at Amazon", subject="Transaction alert",
                                             sender="Bank <alerts@hdfcbank.net>")))


if __name__ == "__main__":
    unittest.main()
