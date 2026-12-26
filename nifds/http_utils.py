"""Shared loopback HTTP validation and safe outbound network diagnostics."""

import re
import socket
import ssl
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.error import URLError

_DIGITS = re.compile(r"[0-9]+")
TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{32,128}")


def parse_content_length(headers, max_bytes, *, allow_zero=True):
    """Strictly parse a single Content-Length header and reject Transfer-Encoding."""
    if headers.get_all("Transfer-Encoding"):
        raise ValueError("Transfer-Encoding is not supported.")
    values = headers.get_all("Content-Length")
    if values is None:
        return 0 if allow_zero else -1
    if len(values) != 1:
        raise ValueError("Duplicate Content-Length header.")
    text = values[0].strip()
    if not _DIGITS.fullmatch(text):
        raise ValueError("Invalid Content-Length header.")
    size = int(text)
    if size > max_bytes or (size == 0 and not allow_zero):
        raise ValueError("Request size out of allowed bounds.")
    return size


def check_loopback_headers(headers, host, *, require_origin=True):
    """Verify Host (and optionally Origin) match the exact bound loopback address."""
    if headers.get_all("Host") != [host]:
        return False
    if require_origin and headers.get_all("Origin") != ["http://" + host]:
        return False
    return True


def describe_network_error(exc, service="Service"):
    """Classify outbound network exceptions safely without exposing URLs, paths, or secrets."""
    reason = exc.reason if isinstance(exc, URLError) else exc
    if isinstance(reason, ssl.SSLCertVerificationError):
        return f"{service} TLS certificate check failed. Verify your PC date/time and trusted certificates."
    if isinstance(reason, ssl.SSLError):
        return f"{service} TLS connection failed. Check proxy or firewall settings."
    if isinstance(reason, TimeoutError | socket.timeout):
        return f"{service} request timed out. Check your internet connection and retry."
    if isinstance(reason, socket.gaierror):
        return f"Could not resolve {service} host. Check DNS and internet connectivity."
    if isinstance(reason, ConnectionRefusedError):
        return f"{service} refused the connection. Check firewall or proxy settings."
    if isinstance(reason, ConnectionResetError | BrokenPipeError):
        return f"{service} connection was interrupted. Retry in a moment."
    return f"{service} did not respond. Check your internet connection and retry."


def parse_server_skew(headers, local_utc=None):
    """Return local_time - server_date in seconds using the HTTP Date header, or None."""
    if not headers:
        return None
    raw = headers.get("Date")
    if not raw:
        return None
    try:
        server = parsedate_to_datetime(raw)
        if server.tzinfo is None:
            return None
        now = local_utc or datetime.now(UTC)
        return round((now.astimezone(UTC) - server.astimezone(UTC)).total_seconds(), 1)
    except (TypeError, ValueError, OverflowError):
        return None
