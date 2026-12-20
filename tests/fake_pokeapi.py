"""In-process fake PokéAPI upstream serving the trimmed fixtures.

Routes mirror the subset the client reads:
- GET /pokemon-species?limit=... -> fixtures/pokeapi/index.json (one entry per
                                    National Dex species; the /pokemon list
                                    includes alternate forms and must 404)
- GET /pokemon/{id}             -> fixtures/pokeapi/pokemon/{id}.json
- GET /pokemon-species/{id}     -> fixtures/pokeapi/species/{id}.json with the
                                   evolution-chain URL rewritten to this host
- GET /evolution-chain/{id}     -> fixtures/pokeapi/evolution-chain/{id}.json
- GET /sprites/{id}.gif         -> real Showdown GIF from fixtures/sprites/{id}.gif
                                   when present, else a Pillow-generated
                                   multi-frame GIF placeholder
"""

import io
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from PIL import Image

FIXTURES = Path(__file__).parent / "fixtures" / "pokeapi"
SPRITES = Path(__file__).parent / "fixtures" / "sprites"


def make_gif(seed: int) -> bytes:
    frames = [
        Image.new("RGBA", (48, 48), ((seed * 40 + i * 80) % 256, 80, 200, 255))
        for i in range(3)
    ]
    buffer = io.BytesIO()
    frames[0].save(
        buffer,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        loop=0,
        duration=120,
    )
    return buffer.getvalue()


class FakePokeAPI:
    def __init__(self):
        self._gifs: dict[int, bytes] = {}
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            kwargs={"poll_interval": 0.05},
            daemon=True,
        )
        self._thread.start()
        self.url = f"http://127.0.0.1:{self._server.server_address[1]}"
        self.sprite_url = f"{self.url}/sprites"

    def stop(self) -> None:
        self._server.shutdown()
        self._thread.join(timeout=5)
        self._server.server_close()

    def _gif(self, species_id: int) -> bytes:
        if species_id not in self._gifs:
            fixture = SPRITES / f"{species_id}.gif"
            self._gifs[species_id] = (
                fixture.read_bytes() if fixture.exists() else make_gif(species_id)
            )
        return self._gifs[species_id]

    def _handler(self):
        fake = self

        def load_json(kind: str, name: str) -> dict | None:
            path = FIXTURES / kind / f"{name}.json"
            if not path.exists():
                return None
            return json.loads(path.read_text(encoding="utf-8"))

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):  # Silence test output.
                pass

            def _send(self, status: int, body: bytes, content_type: str) -> None:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:
                parsed = urlparse(self.path)
                path = parsed.path.rstrip("/")
                not_found = lambda: self._send(
                    404, b'{"detail": "Not Found."}', "application/json"
                )
                if path == "/pokemon-species" and "limit" in parse_qs(parsed.query):
                    index = load_json("", "index")
                    body = json.dumps(index).encode()
                    self._send(200, body, "application/json")
                elif path == "/pokemon":
                    # Regression guard: the /pokemon list includes alternate
                    # forms whose ids 404 on /pokemon-species/{id}; the client
                    # must not use it as the search index.
                    return not_found()
                elif path.startswith("/pokemon-species/"):
                    species = load_json("species", path.rsplit("/", 1)[1])
                    if species is None:
                        return not_found()
                    chain_id = (
                        species["evolution_chain"]["url"].rstrip("/").rsplit("/", 1)[1]
                    )
                    species["evolution_chain"]["url"] = (
                        f"{fake.url}/evolution-chain/{chain_id}/"
                    )
                    self._send(200, json.dumps(species).encode(), "application/json")
                elif path.startswith("/pokemon/"):
                    pokemon = load_json("pokemon", path.rsplit("/", 1)[1])
                    if pokemon is None:
                        return not_found()
                    self._send(200, json.dumps(pokemon).encode(), "application/json")
                elif path.startswith("/evolution-chain/"):
                    chain = load_json("evolution-chain", path.rsplit("/", 1)[1])
                    if chain is None:
                        return not_found()
                    self._send(200, json.dumps(chain).encode(), "application/json")
                elif path.startswith("/sprites/") and path.endswith(".gif"):
                    name = path[len("/sprites/") : -len(".gif")]
                    if not name.isdecimal():
                        return not_found()
                    self._send(200, fake._gif(int(name)), "image/gif")
                else:
                    return not_found()

        return Handler


@pytest.fixture
def fake_pokeapi():
    fake = FakePokeAPI()
    yield fake
    fake.stop()
