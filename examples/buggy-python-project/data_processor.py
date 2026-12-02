import json
import logging
from typing import Any, Dict

logger = logging.getLogger(__name__)


def load_user_profile(file_path: str) -> Dict[str, Any]:
    """
    ANTI-PATTERN 3: Risky I/O and JSON parsing with bare except that only prints,
    missing structured diagnostics and exception traceback.
    """
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except:
        # ANTI-PATTERN 3: Bare except (catches everything including SystemExit)
        print("An error occurred loading profile")
        return {}


def get_nested_config_value(config: Dict[str, Any], key: str) -> Any:
    """
    ANTI-PATTERN 4: Swallowed KeyError with ellipsis (...) placeholder.
    """
    try:
        return config["settings"]["database"][key]
    except KeyError:
        ...


def parse_payload_properly(raw_json: str) -> Dict[str, Any]:
    """
    GOOD PRACTICE: Handled with full diagnostic logger.exception.
    Should NOT be flagged by the scanner.
    """
    try:
        return json.loads(raw_json)
    except json.JSONDecodeError as err:
        logger.exception("Failed to parse JSON payload: %s", err)
        return {}
