"""Local Web startup must never take ownership of other listening processes."""

import asyncio
import socket

import pytest

from apps.web import server


@pytest.mark.parametrize("api_port", [52101, 52102])
def test_sidecar_collision_fails_before_starting_threads(monkeypatch, api_port):
    monkeypatch.setattr(server, "START_API", True)
    monkeypatch.setattr(server, "WEB_PORT", 52100)
    monkeypatch.setattr(server, "API_PORT", api_port)
    monkeypatch.setattr(server, "DRAW_PORT", 52101)
    monkeypatch.setattr(server, "FILM_PORT", 52102)
    monkeypatch.setattr(server.threading.Thread, "start", lambda self: pytest.fail("started a sidecar"))
    with pytest.raises(ValueError, match=rf"{api_port}.*VIDEOAGENTS_API_PORT"):
        server.main()


def test_disabled_sidecars_and_external_api_do_not_reserve_ports(monkeypatch):
    monkeypatch.setattr(server, "START_API", False)
    monkeypatch.setattr(server, "API_PORT", server.WEB_PORT)
    monkeypatch.setattr(server, "DRAW_PORT", 0)
    monkeypatch.setattr(server, "FILM_PORT", 0)
    server._validate_local_ports()
    asyncio.run(server._ensure_api_ready())


def test_busy_api_port_leaves_python_listener_alone(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("must not query, start or terminate processes on an occupied API port")

    monkeypatch.setattr(server, "START_API", True)
    monkeypatch.setattr(server, "API_PROCESS", None)
    monkeypatch.setattr(server, "API_START_LOCK", None)
    monkeypatch.setattr(server.subprocess, "Popen", unexpected)
    monkeypatch.setattr(server.os, "kill", unexpected)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        monkeypatch.setattr(server, "API_PORT", port)

        async def start():
            async with server.lifespan(server.app):
                pytest.fail("must not connect to an unrelated API")

        with pytest.raises(RuntimeError, match=rf"{port}.*VIDEOAGENTS_API_PORT"):
            asyncio.run(start())
        with socket.create_connection(listener.getsockname(), timeout=1):
            listener.settimeout(1)
            conn, _ = listener.accept()
            conn.close()
