"""Server-side request forgery guard for user-supplied AI endpoints.

Users may point their account at any OpenAI-compatible URL. Without this check they could make
the server call internal services (databases, cloud metadata at 169.254.169.254, admin panels).
Private addresses are allowed only when the operator enables them (self-hosted setups with a
local model).

Two layers:
1. `validate_endpoint` checks the URL when settings are saved (clear error for the user).
2. `public_only_http_client` checks the resolved IP *at connection time* and connects to exactly
   that IP, so DNS rebinding (a hostname that resolves to a public IP when checked and a private
   one when used) and redirects to internal addresses cannot reach the internal network.
"""

import ipaddress
import socket
from urllib.parse import urlsplit

# The OpenAI SDK's HTTP stack (httpx2/httpcore2, not the separate httpx package).
import httpcore2 as httpcore
import httpx2 as httpx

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


def resolve_public_address(host: str, port: int) -> str:
    """Resolve `host` and return one address, refusing if any resolved address is not public."""
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror:
        raise UnsafeEndpointError("The endpoint host name could not be resolved.") from None
    addresses = [info[4][0] for info in infos]
    if not addresses or any(not ipaddress.ip_address(address).is_global for address in addresses):
        raise UnsafeEndpointError("Private, local and internal network addresses are not allowed on this server.")
    return addresses[0]


class _PublicOnlyNetworkBackend(httpcore.SyncBackend):
    def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        # Connect to the validated IP; TLS still verifies the certificate against the host name.
        address = resolve_public_address(host, port)
        return super().connect_tcp(
            address, port, timeout=timeout, local_address=local_address, socket_options=socket_options
        )


def public_only_http_client(timeout_seconds: float) -> httpx.Client:
    transport = httpx.HTTPTransport(retries=0)
    # httpx has no public hook for the network backend; tests assert this attribute still exists.
    transport._pool._network_backend = _PublicOnlyNetworkBackend()
    # No redirects and no proxy environment variables for user-controlled endpoints.
    return httpx.Client(transport=transport, follow_redirects=False, trust_env=False, timeout=timeout_seconds)
