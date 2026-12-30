import unittest
from decimal import Decimal

from store.orders import OrderItem, subtotal


class OrderTest(unittest.TestCase):
    def test_subtotal(self):
        book = OrderItem("book", Decimal("18.00"), 2)
        self.assertEqual(subtotal([book]), Decimal("36.00"))
