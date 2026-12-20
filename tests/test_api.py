import socket

import httpx
import pytest
from fastapi.testclient import TestClient

from pokedex.app import create_app
from pokedex.pokeapi import PokeAPIClient


def make_app(fake_pokeapi, tmp_path):
    client = PokeAPIClient(
        base_url=fake_pokeapi.url,
        sprite_base_url=fake_pokeapi.sprite_url,
        cache_dir=tmp_path / "cache",
        timeout=2.0,
    )
    return create_app(db_path=tmp_path / "pokedex.sqlite3", pokeapi=client)


def closed_port_url() -> str:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    return f"http://127.0.0.1:{port}"


DEX = [
    (1, "Bulbasaur"),
    (2, "Ivysaur"),
    (3, "Venusaur"),
    (4, "Charmander"),
    (5, "Charmeleon"),
    (6, "Charizard"),
    (7, "Squirtle"),
    (8, "Wartortle"),
    (9, "Blastoise"),
    (25, "Pikachu"),
    (26, "Raichu"),
    (172, "Pichu"),
]


def test_health(fake_pokeapi, tmp_path):
    assert TestClient(make_app(fake_pokeapi, tmp_path)).get("/healthz").json() == {
        "status": "ok"
    }


def test_blank_search_lists_full_dex(fake_pokeapi, tmp_path):
    with TestClient(make_app(fake_pokeapi, tmp_path)) as client:
        response = client.get("/api/v1/pokemon")
        assert response.status_code == 200
        assert response.json() == {"items": [{"id": i, "name": n} for i, n in DEX]}


def test_search_prefix_case_insensitive(fake_pokeapi, tmp_path):
    with TestClient(make_app(fake_pokeapi, tmp_path)) as client:
        assert client.get("/api/v1/pokemon?q=PIK").json() == {
            "items": [{"id": 25, "name": "Pikachu"}]
        }
        assert client.get("/api/v1/pokemon?q=p").json() == {
            "items": [
                {"id": 25, "name": "Pikachu"},
                {"id": 172, "name": "Pichu"},
            ]
        }
        assert client.get("/api/v1/pokemon?q=zzz").json() == {"items": []}


def test_index_uses_pokemon_species_not_pokemon_list(fake_pokeapi, tmp_path):
    # The /pokemon list includes alternate forms (e.g. Pikachu-rock-star, ids
    # 10080+) whose detail 404s on /pokemon-species/{id}; the fake refuses it.
    assert httpx.get(f"{fake_pokeapi.url}/pokemon?limit=2000").status_code == 404
    with TestClient(make_app(fake_pokeapi, tmp_path)) as client:
        response = client.get("/api/v1/pokemon?q=pika")
        assert response.status_code == 200
        assert response.json() == {"items": [{"id": 25, "name": "Pikachu"}]}
        full = client.get("/api/v1/pokemon").json()["items"]
        assert len(full) == len(DEX)
        assert all(item["name"] == item["name"].capitalize() for item in full)


def test_species_detail(fake_pokeapi, tmp_path):
    with TestClient(make_app(fake_pokeapi, tmp_path)) as client:
        response = client.get("/api/v1/pokemon/25")
        assert response.status_code == 200
        assert response.json() == {
            "id": 25,
            "name": "Pikachu",
            "types": ["Electric"],
            "height_m": 0.4,
            "weight_kg": 6.0,
            "stats": {
                "HP": 35,
                "Attack": 55,
                "Defense": 40,
                "Sp. Atk": 50,
                "Sp. Def": 50,
                "Speed": 90,
            },
            "weak_to": [{"type": "Ground", "multiplier": 2}],
            "evolution": [
                {"id": 172, "name": "Pichu"},
                {"id": 25, "name": "Pikachu"},
                {"id": 26, "name": "Raichu"},
            ],
            "forms": [{"id": 25, "name": "Pikachu"}],
            "sprite_url": "/api/v1/sprite/25.gif",
            "starter": True,
        }
        evolution_only = client.get("/api/v1/pokemon/2")
        assert evolution_only.status_code == 200
        assert evolution_only.json()["name"] == "Ivysaur"
        assert evolution_only.json()["starter"] is False
        assert evolution_only.json()["evolution"] == [
            {"id": 1, "name": "Bulbasaur"},
            {"id": 2, "name": "Ivysaur"},
            {"id": 3, "name": "Venusaur"},
        ]


def test_species_detail_lists_varieties_as_forms(fake_pokeapi, tmp_path):
    with TestClient(make_app(fake_pokeapi, tmp_path)) as client:
        raichu = client.get("/api/v1/pokemon/26")
        assert raichu.status_code == 200
        assert raichu.json()["forms"] == [
            {"id": 26, "name": "Raichu"},
            {"id": 10100, "name": "Raichu Alola"},
        ]
        # A single-variety species still lists its default form only.
        bulbasaur = client.get("/api/v1/pokemon/1")
        assert bulbasaur.json()["forms"] == [{"id": 1, "name": "Bulbasaur"}]


def test_form_detail_resolves_species_by_pointer(fake_pokeapi, tmp_path):
    with TestClient(make_app(fake_pokeapi, tmp_path)) as client:
        response = client.get("/api/v1/pokemon/10100")  # Raichu Alola
        assert response.status_code == 200
        assert response.json() == {
            "id": 10100,
            "name": "Raichu Alola",
            "types": ["Electric", "Psychic"],
            "height_m": 0.7,
            "weight_kg": 21.0,
            "stats": {
                "HP": 60,
                "Attack": 85,
                "Defense": 50,
                "Sp. Atk": 95,
                "Sp. Def": 85,
                "Speed": 110,
            },
            "weak_to": [
                {"type": "Bug", "multiplier": 2},
                {"type": "Dark", "multiplier": 2},
                {"type": "Ghost", "multiplier": 2},
                {"type": "Ground", "multiplier": 2},
            ],
            # Species data comes from the pokemon's species pointer (26).
            "evolution": [
                {"id": 172, "name": "Pichu"},
                {"id": 25, "name": "Pikachu"},
                {"id": 26, "name": "Raichu"},
            ],
            "forms": [
                {"id": 26, "name": "Raichu"},
                {"id": 10100, "name": "Raichu Alola"},
            ],
            "sprite_url": "/api/v1/sprite/10100.gif",
            "starter": False,
        }


def test_unknown_species_404(fake_pokeapi, tmp_path):
    with TestClient(make_app(fake_pokeapi, tmp_path)) as client:
        assert client.get("/api/v1/pokemon/99999").status_code == 404


def test_offline_without_cache_is_503(tmp_path):
    dead = closed_port_url()
    client = PokeAPIClient(
        base_url=dead,
        sprite_base_url=dead,
        cache_dir=tmp_path / "cache",
        timeout=0.3,
    )
    with TestClient(create_app(db_path=tmp_path / "db.sqlite3", pokeapi=client)) as app:
        assert app.get("/api/v1/pokemon").status_code == 503
        assert app.get("/api/v1/pokemon").json() == {"detail": "offline"}
        assert app.get("/api/v1/pokemon/25").status_code == 503
        assert app.get("/api/v1/sprite/25.gif").status_code == 503


def test_stale_cache_serves_after_upstream_stops(fake_pokeapi, tmp_path):
    with TestClient(make_app(fake_pokeapi, tmp_path)) as client:
        assert client.get("/api/v1/pokemon").status_code == 200
        detail = client.get("/api/v1/pokemon/25")
        assert detail.status_code == 200
        sprite = client.get("/api/v1/sprite/25.gif")
        assert sprite.status_code == 200
        fake_pokeapi.stop()
        assert client.get("/api/v1/pokemon").status_code == 200
        assert client.get("/api/v1/pokemon/25").json() == detail.json()
        cached_sprite = client.get("/api/v1/sprite/25.gif")
        assert cached_sprite.status_code == 200
        assert cached_sprite.content == sprite.content


def test_sprite_content_types(fake_pokeapi, tmp_path):
    with TestClient(make_app(fake_pokeapi, tmp_path)) as client:
        gif = client.get("/api/v1/sprite/25.gif")
        assert gif.status_code == 200
        assert gif.headers["content-type"] == "image/gif"
        assert gif.content[:6] == b"GIF89a"
        png = client.get("/api/v1/sprite/25.png")
        assert png.status_code == 200
        assert png.headers["content-type"] == "image/png"
        assert png.content[:8] == b"\x89PNG\r\n\x1a\n"


@pytest.mark.parametrize("favorite_id", [2, 26, 172, 99999])
def test_favorite_must_be_a_starter(fake_pokeapi, tmp_path, favorite_id):
    with TestClient(make_app(fake_pokeapi, tmp_path)) as client:
        response = client.put(
            "/api/v1/profile",
            json={"nickname": "Ace", "favorite_id": favorite_id},
        )
        assert response.status_code == 422
        ok = client.put("/api/v1/profile", json={"nickname": "Ace", "favorite_id": 25})
        assert ok.status_code == 200
