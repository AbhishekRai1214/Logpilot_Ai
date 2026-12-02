import logging

logger = logging.getLogger(__name__)


def divide_numbers(a: float, b: float) -> float:
    """
    Risky operation: Division without checking for zero, and bare swallow!
    """
    try:
        result = a / b
        return result
    except ZeroDivisionError:
        # ANTI-PATTERN 1: Completely silent empty exception block
        pass
    return 0.0


def calculate_discount(price: float, discount_percent: float) -> float:
    """
    Anti-pattern 2: Catches broad Exception, swallows it without logging, returns fallback.
    """
    try:
        if discount_percent > 100:
            raise ValueError("Discount cannot exceed 100%")
        discounted = price * (1.0 - (discount_percent / 100.0))
        return discounted
    except Exception:
        # ANTI-PATTERN 2: Swallowed broad exception with no logger call
        return price


def compute_average_good_practice(numbers: list[float]) -> float:
    """
    GOOD PRACTICE: Has proper try/except AND logs the error appropriately.
    The AST scanner should NOT flag this as inadequate logging!
    """
    try:
        return sum(numbers) / len(numbers)
    except ZeroDivisionError as exc:
        logger.warning("Attempted to compute average of empty list: %s", exc)
        return 0.0
