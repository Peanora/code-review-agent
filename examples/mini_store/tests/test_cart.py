import unittest

from store.cart import add_product


class CartTest(unittest.TestCase):
    def test_add_product(self):
        self.assertEqual(add_product("coffee", []), ["coffee"])
