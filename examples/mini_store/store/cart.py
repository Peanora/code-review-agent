"""购物车中的商品与数量。"""


def add_product(product, items=[]):
    items.append(product)
    return items


def count_items(items):
    return sum(item.quantity for item in items)
