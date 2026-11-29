"""Server-side request forgery guard for user-supplied AI endpoints.

Users may point their account at any OpenAI-compatible URL. Without this check they could make
the server call internal services (databases, cloud metadata at 169.254.169.254, admin panels).
Private addresses are allowed only when the operator enables them (self-hosted setups with a
local model). The check runs when settings are saved and again before each use; DNS rebinding
between the check and the request is a residual risk documented in docs/SECURITY.md.
"""

import ipaddress
import socket
from urllib.parse import urlsplit

from app.core.errors import AppError


class UnsafeEndpointError(AppError):
    code = "unsafe_endpoint"


def validate_endpoint(url: str, *, allow_private: bool) -> str:
    """Return a normalised base URL or raise UnsafeEndpointError."""
    parts = urlsplit(url.strip())
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise UnsafeEndpointError("The endpoint must be an http(s) URL, e.g. https://api.example.com/v1.")
    if parts.username or parts.password:
        raise UnsafeEndpointError("Put the API key in the key field, not in the URL.")
    if parts.query or parts.fragment:
        raise UnsafeEndpointError("The endpoint URL must not contain a query string or fragment.")

    if not allow_private:
        try:
            infos = socket.getaddrinfo(parts.hostname, parts.port or (443 if parts.scheme == "https" else 80))
        except socket.gaierror:
            raise UnsafeEndpointError("The endpoint host name could not be resolved.") from None
        for info in infos:
            address = ipaddress.ip_address(info[4][0])
            if not address.is_global:
                raise UnsafeEndpointError(
                    "Private, local and internal network addresses are not allowed on this server."
                )

    return f"{parts.scheme}://{parts.netloc}{parts.path.rstrip('/')}"
