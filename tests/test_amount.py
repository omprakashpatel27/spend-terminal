import unittest

from spend.domain.models import AmountSource
from spend.parsing.amount import AmountExtractor
from tests.helpers import message


class AmountExtractorTest(unittest.TestCase):
    def setUp(self):
        self.extract = AmountExtractor().extract

    def test_paid_line_beats_restaurant_invoice(self):
        msg = message("BILL DETAILS Paneer Roll x1 ₹199 Taxes ₹10.55 Paid Via Bank ₹239",
                      pdf="Invoice Total 221.49")
        amount = self.extract(msg)
        self.assertEqual(amount.value, 239)
        self.assertEqual(amount.source, AmountSource.PAID_LABEL)

    def test_grand_total_beats_item_prices(self):
        msg = message("Order Items 1 x Banana ₹34.00 Item Bill ₹487.00 Grand Total ₹500.00",
                      pdf="Invoice Value 1")
        self.assertEqual(self.extract(msg).value, 500)

    def test_total_paid_with_dash(self):
        self.assertEqual(self.extract(message("1 X Rice Bowl Total paid - ₹288.25")).value, 288.25)

    def test_rupee_sign_with_dot(self):
        msg = message("Item(s) total ₨. 245 Delivery charges ₨. 40 Amount Payable on Delivery ₨. 285")
        self.assertEqual(self.extract(msg).value, 285)

    def test_old_rs_format(self):
        msg = message("Price/ Unit: Rs. 139, Sub Total: Rs. 179) Total Amount: Rs. 179")
        self.assertEqual(self.extract(msg).value, 179)

    def test_bare_total_ignores_sub_total(self):
        msg = message("Sub Total : Rs.285.66 Discount : - Rs.65.00 Total 10003.4 INR")
        self.assertEqual(self.extract(msg).value, 10003.4)

    def test_falls_back_to_invoice_pdf(self):
        msg = message("Please find your invoice attached.",
                      pdf="Description Qty Grand Total 2475.24 123.76 0.0 2599.00 Amount in words")
        amount = self.extract(msg)
        self.assertEqual(amount.value, 2599.0)
        self.assertEqual(amount.source, AmountSource.INVOICE_PDF)

    def test_none_without_amount(self):
        self.assertIsNone(self.extract(message("Your order has shipped. Track it here.")))


if __name__ == "__main__":
    unittest.main()
