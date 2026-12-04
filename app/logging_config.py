import logging
import os
import re
import sys
import traceback

import structlog


_SAFE_DEVICE_ID = re.compile(r"(?:RTR|SW|SWT|SRV)-[0-9]{1,10}", re.IGNORECASE)
_SENSITIVE_FIELDS = {"password", "token", "api_key", "authorization", "secret"}


class SafeBoundLogger(structlog.stdlib.BoundLogger):
    def exception(self, event, *args, **kwargs):
        kwargs.setdefault("exc_info", True)
        return self._proxy_to_logger("error", event, *args, **kwargs)


def safe_device_id(device_id: str) -> str:
    return device_id if _SAFE_DEVICE_ID.fullmatch(device_id) else "<redacted>"


def safe_exception_trace(logger, method_name, event_dict):
    exc_info = event_dict.pop("exc_info", None)
    if exc_info:
        exception_info = exc_info if isinstance(exc_info, tuple) else sys.exc_info()
        if exception_info[2] is not None:
            event_dict["stack_trace"] = [
                {"file": os.path.basename(frame.filename), "line": frame.lineno, "function": frame.name}
                for frame in traceback.extract_tb(exception_info[2])
            ]
    return event_dict


def redact_sensitive_fields(logger, method_name, event_dict):
    for key in event_dict:
        if isinstance(key, str) and key.lower() in _SENSITIVE_FIELDS:
            event_dict[key] = "***"
    return event_dict


def configure_logging() -> None:
    structlog.configure(
        processors=[
            structlog.stdlib.filter_by_level,
            structlog.contextvars.merge_contextvars,
            structlog.stdlib.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            safe_exception_trace,
            redact_sensitive_fields,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=SafeBoundLogger,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=False,
    )
    logger = logging.getLogger("netpulse")
    logger.setLevel(logging.INFO)
    if not any(getattr(handler, "_netpulse_handler", False) for handler in logger.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(message)s"))
        handler._netpulse_handler = True
        logger.addHandler(handler)
    logger.propagate = False