"""Structured JSON logging with automatic PII masking."""

import logging
import sys

from pythonjsonlogger import jsonlogger

from backend.core.pii import mask_dict_pii, mask_text_pii


class PIIMaskingFilter(logging.Filter):
    """Mask PII inside log messages and structured extra attributes."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = mask_text_pii(record.msg)
        if record.args:
            if isinstance(record.args, dict):
                record.args = mask_dict_pii(record.args)
            elif isinstance(record.args, tuple):
                record.args = tuple(
                    mask_text_pii(a) if isinstance(a, str) else mask_dict_pii(a) if isinstance(a, dict) else a
                    for a in record.args
                )
        return True


def configure_logging(level: str = "INFO") -> None:
    """Configure root logger for structured JSON output with PII masking."""
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))

    handler = logging.StreamHandler(sys.stdout)
    formatter = jsonlogger.JsonFormatter(
        "%(asctime)s %(levelname)s %(name)s %(message)s",
        rename_fields={"asctime": "timestamp", "levelname": "level", "name": "logger"},
    )
    handler.setFormatter(formatter)
    handler.addFilter(PIIMaskingFilter())

    root.handlers.clear()
    root.addHandler(handler)
