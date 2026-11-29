"""SSRF protections for user-supplied AI endpoints, exercised against real local HTTP servers."""

import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app.schemas.analysis import ConnectionProbe
from app.services.ai import endpoint_safety
from app.services.ai.openai_provider import OpenAICompatibleProvider
from app.services.ai.provider import AIProviderError, ProviderConfig

COMPLETION = {
    "id": "c", "object": "chat.completion", "created": 0, "model": "m",
    "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": '{"status": "ok"}', "refusal": None}}],
}


class Server:
    """Local server recording hits; optionally redirects every request elsewhere."""

    def __init__(self, redirect_to: str | None = None) -> None:
        self.hits = 0
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                outer.hits += 1
                self.rfile.read(int(self.headers.get("content-length", 0)))
                if redirect_to:
                    self.send_response(307)
                    self.send_header("Location", redirect_to)
                    self.end_headers()
                    return
                body = json.dumps(COMPLETION).encode()
                self.send_response(200)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.httpd = HTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()


@pytest.fixture
def server():
    instance = Server()
    yield instance
    instance.close()


def provider(base_url: str, public_only: bool) -> OpenAICompatibleProvider:
    return OpenAICompatibleProvider(
        ProviderConfig(mode="custom", label="t", model="m", api_key=None, base_url=base_url, public_only=public_only),
        timeout_seconds=5,
    )


def test_dns_rebinding_to_private_address_never_connects(server, monkeypatch):
    # The host passed validation earlier (public), but now resolves to loopback.
    monkeypatch.setattr(
        endpoint_safety.socket, "getaddrinfo",
        lambda host, port, **_: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port))],
    )
    with pytest.raises(AIProviderError, match="private or internal"):
        provider(f"http://rebinding.example:{server.port}/v1", public_only=True).generate(
            system="s", user="u", schema=ConnectionProbe
        )
    assert server.hits == 0


def test_connection_goes_to_the_validated_address(server, monkeypatch):
    """The client connects to the IP that was checked, not to a fresh lookup of the host name."""
    monkeypatch.setattr(endpoint_safety, "resolve_public_address", lambda host, port: "127.0.0.1")
    result = provider(f"http://unresolvable-name.invalid:{server.port}/v1", public_only=True).generate(
        system="s", user="u", schema=ConnectionProbe
    )
    assert result.output.status == "ok" and server.hits == 1


def test_redirects_are_not_followed(server):
    redirector = Server(redirect_to=f"http://127.0.0.1:{server.port}/v1/chat/completions")
    try:
        with pytest.raises(AIProviderError):
            provider(f"http://127.0.0.1:{redirector.port}/v1", public_only=False).generate(
                system="s", user="u", schema=ConnectionProbe
            )
        assert redirector.hits >= 1 and server.hits == 0
    finally:
        redirector.close()


def test_public_only_client_uses_guarded_backend():
    # Fails loudly if a future httpx version moves the private attribute we rely on.
    client = endpoint_safety.public_only_http_client(5)
    backend = client._transport._pool._network_backend
    assert isinstance(backend, endpoint_safety._PublicOnlyNetworkBackend)
    assert client.follow_redirects is False


def test_resolve_public_address_rejects_mixed_answers(monkeypatch):
    monkeypatch.setattr(
        endpoint_safety.socket, "getaddrinfo",
        lambda host, port, **_: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.7", port)),
        ],
    )
    with pytest.raises(endpoint_safety.UnsafeEndpointError):
        endpoint_safety.resolve_public_address("mixed.example", 443)
