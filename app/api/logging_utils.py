import logging
import sys

from app.api.config import settings


def _json_formatter():
    try:
        from pythonjsonlogger.json import JsonFormatter
    except Exception:
        from pythonjsonlogger import jsonlogger as _legacy
        JsonFormatter = _legacy.JsonFormatter
    return JsonFormatter(
        fmt="%(asctime)s %(levelname)s %(name)s %(message)s %(service)s",
        rename_fields={"asctime": "timestamp", "levelname": "level", "name": "logger"},
    )


class _ServiceFilter(logging.Filter):
    def __init__(self, service_name: str):
        super().__init__()
        self.service_name = service_name

    def filter(self, record: logging.LogRecord) -> bool:
        record.service = self.service_name  # type: ignore[attr-defined]
        return True


def configure_logging(service_name: str = "linkpulse-api") -> None:
    root = logging.getLogger()
    root.handlers.clear()
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(_json_formatter())
    handler.addFilter(_ServiceFilter(service_name))
    root.addHandler(handler)
    root.setLevel(settings.app_log_level.upper())
    logging.getLogger("uvicorn.access").setLevel(settings.app_log_level.upper())
