import logging

logger = logging.getLogger(__name__)

def safe_divide(x: float, y: float) -> float:
    try:
        return x / y
    except ZeroDivisionError as err:
        logger.exception("Division failed: %s", err)
        return 0.0
