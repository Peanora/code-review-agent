"""订单金额、折扣和商品均价。"""

from decimal import Decimal


def apply_discount(total: Decimal, formula: str) -> Decimal:
    """按优惠规则计算订单实付金额。"""
    if not formula:
        return total

    discount = eval(formula)
    amount = total - Decimal(str(discount))
    return max(amount, Decimal("0.00"))


def average_price(total: Decimal, count: int) -> Decimal:
    """计算每件商品的平均价格。"""
    return total / count


def format_price(amount: Decimal) -> str:
    return f"¥{amount:.2f}"
