import unittest

from spend.domain.models import Item
from spend.parsing.profiles import ProfileRegistry
from tests.helpers import message


def items(merchant, **kwargs):
    return ProfileRegistry().for_merchant(merchant).items.extract(message(**kwargs))


class ItemExtractionTest(unittest.TestCase):
    def test_swiggy(self):
        body = ("ORDER JOURNEY Order ID: 123 BILL DETAILS Paneer Roll x1 ₹199 Cold Coffee x2 ₹180 "
                "Restaurant Packaging ₹11.94 Paid Via Bank ₹400")
        self.assertEqual(items("Swiggy", body=body),
                         [Item("Paneer Roll", 1, 199), Item("Cold Coffee", 2, 180)])

    def test_instamart(self):
        body = ("Order Items 1 x Robusta Banana ₹34.00 2 x Protein Bar 10g ₹158.00 "
                "Order Summary Item Bill ₹192.00")
        self.assertEqual(items("Instamart", body=body),
                         [Item("Robusta Banana", 1, 34), Item("Protein Bar 10g", 2, 158)])

    def test_zomato(self):
        body = "ORDER ID: 70318 Delivered Burrito Place 1 X Rice Bowl (Regular) Total paid - ₹288.25"
        self.assertEqual(items("Zomato", body=body), [Item("Rice Bowl (Regular)", 1, None)])

    def test_dominos(self):
        body = ("Items Qty Price Taco Mexicana Veg (Single) 1 79.00 Sprite 475ml 1 66.66 "
                "Sub Total : Rs.145.66")
        self.assertEqual(items("Dominos", body=body),
                         [Item("Taco Mexicana Veg (Single)", 1, 79), Item("Sprite 475ml", 1, 66.66)])

    def test_bigbasket(self):
        body = ("Sl No. Item Details Qty. Unit Price Sub Total Savings Fruits & Vegetables "
                "1 fresho! Guava 500 g 1.0 Rs. 52.80 Rs. 52.80 Rs. 13.2 "
                "2 fresho! Banana 500 g 2.0 Rs. 49.60 Rs. 99.20 Rs. 12.4 Delivery Charges Rs. 0")
        self.assertEqual(items("BigBasket", body=body),
                         [Item("fresho! Guava 500 g", 1, 52.8), Item("fresho! Banana 500 g", 2, 99.2)])

    def test_amazon(self):
        body = "Order # 402-1234567-1234567 * Photo Printer, White Quantity: 1 9999 INR Total 10003.4 INR"
        self.assertEqual(items("Amazon", body=body), [Item("Photo Printer, White", 1, 9999)])

    def test_flipkart_2014_layout(self):
        body = ("Item (s) Ordered: ---- 1. The Example Book (Estimated Shipment Date: Jan 23, 2014, "
                "Estimated Delivery Date: Jan 24, 2014, Ordered Quantity: 1, Price/ Unit: Rs. 139, "
                "Sub Total: Rs. 179) ---- Total Amount: Rs. 179")
        self.assertEqual(items("Flipkart", body=body), [Item("The Example Book", 1, 139)])

    def test_flipkart_2019_layout(self):
        body = ("Plus member. click here Example Paperback ₨. 245.0 Delivery by Tue, "
                "Jan 01, 2019 Seller: TrueRetail Qty: 1 Amount Payable on Delivery ₨. 285")
        self.assertEqual(items("Flipkart", body=body),
                         [Item("Example Paperback", 1, 245)])

    def test_flipkart_2019_two_items(self):
        body = ("Plus member. click here Phone X (Blue, 64 GB) ₨. 14999.0 Delivery by Wed, Aug 14 "
                "Seller: ShopA Delivery charges ₨. 40 Qty: 1 Delivery discount ₨. -40 "
                "Protection Plan for 1 Year ₨. 799.0 Delivery Details will be sent "
                "Seller: ShopB Qty: 2 Item(s) total ₨. 15798 Amount Paid ₨. 15798")
        self.assertEqual(items("Flipkart", body=body),
                         [Item("Phone X (Blue, 64 GB)", 1, 14999), Item("Protection Plan for 1 Year", 2, 799)])

    def test_uber_trip(self):
        body = "Total ₹99.00 Trip details Auto 3.20 kilometres, 12 minutes License Plate: X"
        self.assertEqual(items("Uber", body=body, subject="Your Thursday morning trip with Uber"),
                         [Item("Auto ride · 3.20 km, 12 min")])

    def test_indigo_flight(self):
        body = ("Date From (Terminal) Departs Flight Number 01 Jan 26 Delhi 22:10 6E 123 ( A321) "
                "21:10 Mumbai (T 1) 00:20+1")
        self.assertEqual(items("IndiGo", body=body),
                         [Item("Flight 6E 123 Delhi → Mumbai (01 Jan 26)")])

    def test_unknown_layout_uses_subject(self):
        self.assertEqual(items("Amazon", body="no table here", subject="Shipped: “Steel Bottle 1L”"),
                         [Item("Steel Bottle 1L")])


if __name__ == "__main__":
    unittest.main()
