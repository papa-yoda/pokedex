import socket
import threading
import time
from contextlib import contextmanager

import httpx
import pytest
import uvicorn

from pokedex.app import create_app

pytest_plugins = ["fake_pokeapi"]


@pytest.fixture
def live_server(tmp_path, monkeypatch, fake_pokeapi):
    monkeypatch.setenv("POKEDEX_POKEAPI_BASE_URL", fake_pokeapi.url)
    monkeypatch.setenv("POKEDEX_SPRITE_BASE_URL", fake_pokeapi.sprite_url)
    monkeypatch.setenv("POKEDEX_CACHE_DIR", str(tmp_path / "cache"))

    @contextmanager
    def serve():
        app = create_app(db_path=tmp_path / "pokedex.sqlite3")
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning", ws="none"))
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            url = f"http://127.0.0.1:{listener.getsockname()[1]}"
            worker = threading.Thread(
                target=server.run, kwargs={"sockets": [listener]}, daemon=True
            )
            worker.start()
            try:
                deadline = time.monotonic() + 5
                with httpx.Client(timeout=0.2, trust_env=False) as client:
                    while worker.is_alive() and time.monotonic() < deadline:
                        try:
                            if client.get(f"{url}/healthz").json() == {"status": "ok"}:
                                break
                        except httpx.RequestError:
                            pass
                        time.sleep(0.025)
                    else:
                        pytest.fail(
                            "Loopback Uvicorn did not become healthy within 5 seconds"
                        )
                yield url
            finally:
                server.should_exit = True
                worker.join(timeout=5)
                assert not worker.is_alive(), "Loopback Uvicorn did not stop"

    return serve


@pytest.fixture
def live_url(live_server):
    with live_server() as url:
        yield url


@pytest.fixture
def page(page, live_url):
    external_requests = []
    errors = []

    def local_only(route):
        if route.request.url.startswith(f"{live_url}/"):
            route.continue_()
        else:
            external_requests.append(route.request.url)
            route.abort()

    page.context.route("**/*", local_only)
    page.on("pageerror", lambda error: errors.append(str(error)))
    yield page
    assert not external_requests, external_requests
    assert not errors, errors
