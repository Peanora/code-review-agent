"""订单和商品信息。"""

from dataclasses import dataclass
from decimal import Decimal


@dataclass
class OrderItem:
    name: str
    price: Decimal
    quantity: int = 1


def subtotal(items):
    return sum(item.price * item.quantity for item in items)
