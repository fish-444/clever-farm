"""Hide the OAuth `code` and `state` from server access logs.

Kakao sends them in the callback URL's query string, and uvicorn's access log
prints the full path. This filter rewrites those values to "***" before output.
"""
import logging
import re

_SENSITIVE = re.compile(r"(?i)([?&](?:code|state|error_description)=)[^&\s\"]*")


def redact(text: str) -> str:
    return _SENSITIVE.sub(r"\1***", text)


class RedactOAuthQuery(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple) and record.args:
            record.args = tuple(redact(a) if isinstance(a, str) else a for a in record.args)
        elif isinstance(record.msg, str):
            record.msg = redact(record.msg)
        return True


def install(logger_names=("uvicorn.access", "uvicorn.error")) -> None:
    for name in logger_names:
        lg = logging.getLogger(name)
        if not any(isinstance(f, RedactOAuthQuery) for f in lg.filters):
            lg.addFilter(RedactOAuthQuery())
