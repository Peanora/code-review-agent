from decimal import Decimal

from store.orders import OrderItem, subtotal
from store.pricing import format_price


def main():
    items = [OrderItem("coffee", Decimal("12.00"), 2)]
    print(format_price(subtotal(items)))


if __name__ == "__main__":
    main()
